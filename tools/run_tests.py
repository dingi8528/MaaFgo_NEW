"""Run repository-only regressions; each suite gets an isolated interpreter."""
import argparse
import os
from pathlib import Path
import subprocess
import sys


# Balance by observed runtime, keeping each module and its fixtures together.
# The last pattern includes new prefixes outside the first two groups.
COMPONENT_SHARDS = {
    1: "test_[0-9a-e]*.py",
    2: "test_[f-l]*.py",
    3: "test_[!0-9a-l]*.py",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("all", "static", "unit", "component"), default="all")
    parser.add_argument("--component-shard", type=int, choices=COMPONENT_SHARDS,
                        help="Run one CI shard of --suite component (default: all modules)")
    args = parser.parse_args()
    if args.component_shard is not None and args.suite != "component":
        parser.error("只有组件测试支持分组。请指定 --suite component，或移除 --component-shard 运行完整套件。")
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ, PYTHONUTF8="1")
    # Check inline OCR cache keys before loading MaaFramework or running slower suites.
    result = subprocess.run(
        [sys.executable, "-X", "utf8", str(root / "tests/test_inline_ocr_names.py")],
        cwd=root, env=env,
    )
    if result.returncode or args.suite == "static":
        return result.returncode
    # maafw wheels include native binaries; retain an explicitly configured path.
    import maa
    env.setdefault("MAAFW_BINARY_PATH", str(Path(maa.__file__).parent / "bin"))
    suites = []
    if args.suite in ("all", "unit"):
        suites += [
            ["discover", "-s", "tests", "-p", "test_*.py"],
            ["discover", "-s", "tests/unit", "-p", "test_*.py"],
            ["test_special_skill_option_pipeline"],
        ]
    if args.suite in ("all", "component"):
        pattern = COMPONENT_SHARDS.get(args.component_shard, "test_*.py")
        suites.append(["discover", "-s", "tests/component", "-p", pattern])
    for suite in suites:
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-m", "unittest", *suite], cwd=root, env=env,
        )
        if result.returncode:
            return result.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
