"""Repository test selection and preflight checks without native dependencies."""
from fnmatch import fnmatchcase
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("repository_test_runner", ROOT / "tools/run_tests.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class TestRunnerPreflightTests(unittest.TestCase):
    def test_static_check_needs_no_maafw_and_propagates_status(self):
        for status in (0, 1):
            with (
                self.subTest(status=status),
                patch.object(runner.sys, "argv", ["run_tests.py", "--suite", "static"]),
                patch.dict("sys.modules", {"maa": None}),
                patch.object(runner.subprocess, "run", return_value=SimpleNamespace(returncode=status)) as run,
            ):
                self.assertEqual(runner.main(), status)
                run.assert_called_once()
                self.assertEqual(Path(run.call_args.args[0][-1]), ROOT / "tests/test_inline_ocr_names.py")

    def test_failed_static_check_stops_every_regression_suite(self):
        for suite in ("all", "unit", "component"):
            with (
                self.subTest(suite=suite),
                patch.object(runner.sys, "argv", ["run_tests.py", "--suite", suite]),
                patch.dict("sys.modules", {"maa": None}),
                patch.object(runner.subprocess, "run", return_value=SimpleNamespace(returncode=1)) as run,
            ):
                self.assertEqual(runner.main(), 1)
                run.assert_called_once()


class ComponentShardTests(unittest.TestCase):
    def test_workflow_runs_each_component_module_once(self):
        workflow = (ROOT / ".github/workflows/check.yml").read_text("utf-8")
        matrix = next(line for line in workflow.splitlines() if line.strip().startswith("shard:"))
        shards = json.loads(matrix.split(":", 1)[1])
        self.assertCountEqual(shards, runner.COMPONENT_SHARDS.keys())
        files = list((ROOT / "tests/component").rglob("test_*.py"))
        selected = [
            path for shard in shards for path in files
            if fnmatchcase(path.name, runner.COMPONENT_SHARDS[shard])
        ]
        self.assertCountEqual(selected, files)

    def test_component_selection_preserves_preflight_and_propagates_failure(self):
        for shard in (None, *runner.COMPONENT_SHARDS):
            argv = ["run_tests.py", "--suite", "component"]
            if shard is not None:
                argv.extend(["--component-shard", str(shard)])
            with (
                self.subTest(shard=shard),
                patch.object(runner.sys, "argv", argv),
                patch.dict("sys.modules", {"maa": SimpleNamespace(__file__="maa/__init__.py")}),
                patch.object(runner.subprocess, "run", side_effect=[
                    SimpleNamespace(returncode=0), SimpleNamespace(returncode=1),
                ]) as run,
            ):
                self.assertEqual(runner.main(), 1)
                preflight, component = run.call_args_list
                self.assertEqual(Path(preflight.args[0][-1]), ROOT / "tests/test_inline_ocr_names.py")
                pattern = runner.COMPONENT_SHARDS[shard] if shard else "test_*.py"
                self.assertEqual(component.args[0][-5:], ["discover", "-s", "tests/component", "-p", pattern])


if __name__ == "__main__":
    unittest.main()
