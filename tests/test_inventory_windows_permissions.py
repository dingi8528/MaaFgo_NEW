"""Exercise real Windows inventory ACLs using only this user's temporary files."""
import ctypes
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from agent.battle_editor import inventory_storage as storage


def _dacl(path):
    api = ctypes.WinDLL("advapi32")
    size, text = ctypes.c_uint32(), ctypes.c_wchar_p()
    api.GetFileSecurityW(str(path), 4, None, 0, ctypes.byref(size))  # DACL_SECURITY_INFORMATION
    descriptor = ctypes.create_string_buffer(size.value)
    if not api.GetFileSecurityW(str(path), 4, descriptor, size, ctypes.byref(size)):
        raise ctypes.WinError()
    if not api.ConvertSecurityDescriptorToStringSecurityDescriptorW(descriptor, 1, 4, ctypes.byref(text), None):
        raise ctypes.WinError()
    try:
        return text.value
    finally:
        ctypes.WinDLL("kernel32").LocalFree(text)


def _protect(path, rules):
    api = ctypes.WinDLL("advapi32")
    descriptor = ctypes.c_void_p()
    if not api.ConvertStringSecurityDescriptorToSecurityDescriptorW("D:P" + rules, 1, ctypes.byref(descriptor), None):
        raise ctypes.WinError()
    try:
        if not api.SetFileSecurityW(str(path), 0x80000004, descriptor):
            raise ctypes.WinError()
    finally:
        ctypes.WinDLL("kernel32").LocalFree(descriptor)


@unittest.skipUnless(os.name == "nt", "Windows file permissions")
class InventoryPermissionsTests(unittest.TestCase):
    def setUp(self):
        # TemporaryDirectory itself restricts access and would hide the regression.
        self.root = Path(tempfile.gettempdir()) / ("maafgo-acl-" + uuid4().hex)
        self.root.mkdir()
        self.addCleanup(shutil.rmtree, self.root)
        self.directory = self.root / "config/Inventory"
        self.directory.mkdir(parents=True)
        self.capture = {"servants": [{"id": 100100}], "equips": [{"id": 9400010}]}
        self.files = [self.directory / f"player_{kind}.json" for kind in self.capture]
        probe = self.directory / "ordinary.json"
        probe.write_bytes(b"{}")
        self.inherited = re.findall(r"\([^)]*;ID;[^)]*\)", _dacl(probe))
        if not self.inherited:
            self.skipTest("The temporary volume has no distinguishable inherited file permissions")

    def assertInherits(self, path):
        acl = _dacl(path)
        self.assertFalse(acl.startswith("D:P"), acl)
        for rule in self.inherited:
            self.assertIn(rule, acl)

    def _old_inventory(self):
        with tempfile.TemporaryDirectory(dir=self.directory, prefix=".capture-") as temp:
            for path, (kind, rows) in zip(self.files, self.capture.items()):
                old = Path(temp) / path.name
                old.write_bytes(json.dumps({"schema_version": 1, "source": "capture", "kind": kind,
                                            "scan_complete": True, "count": len(rows), kind: rows}).encode())
                os.replace(old, path)
        if all(rule in _dacl(self.files[0]) for rule in self.inherited):
            self.skipTest("This Python version does not restrict temporary directories")

    def test_import_and_backup_inherit_normal_permissions(self):
        storage.save_capture_inventory(self.root, self.capture)
        for path in self.files:
            self.assertInherits(path)
        storage.save_capture_inventory(self.root, self.capture)
        backup, = (self.directory / "capture_backups").iterdir()
        for path in self.files:
            self.assertInherits(path)
            self.assertInherits(backup / path.name)

    def test_repair_unprotected_and_protected_legacy_files_once_without_data_changes(self):
        self._old_inventory()
        _protect(self.files[1], "(A;;FA;;;OW)(A;;FA;;;SY)(A;;FA;;;BA)")
        original = [p.read_bytes() for p in self.files]
        storage.repair_legacy_inventory(self.root)
        for path in self.files:
            self.assertInherits(path)
        after = [(_dacl(p), p.stat().st_ino) for p in self.files]
        storage.repair_legacy_inventory(self.root)
        self.assertEqual([(_dacl(p), p.stat().st_ino) for p in self.files], after)
        self.assertEqual([p.read_bytes() for p in self.files], original)
        self.assertTrue(storage.save_capture_inventory(self.root, self.capture)[1])
        for path in self.files:
            self.assertInherits(path)

    def test_access_denied_does_not_replace_either_file_or_keep_incomplete_backup(self):
        storage.save_capture_inventory(self.root, self.capture)
        original = [path.read_bytes() for path in self.files]
        # Permit the owner to restore the test ACL and clean up, but not to read data.
        _protect(self.files[1], "(A;;SDRCWD;;;OW)(A;;FA;;;SY)")
        try:
            storage.repair_legacy_inventory(self.root)
            with self.assertRaises(storage.EditorError) as failure:
                storage.save_capture_inventory(self.root, self.capture)
            self.assertEqual(failure.exception.code, "capture_inventory_access")
            self.assertIn("礼装", failure.exception.message)
            self.assertIn("停止服务", failure.exception.message)
            self.assertFalse(list((self.directory / "capture_backups").iterdir()))
            self.assertFalse(list(self.directory.glob(".capture-*")))
        finally:
            _protect(self.files[1], "(A;;FA;;;OW)(A;;FA;;;SY)")
        self.assertEqual([path.read_bytes() for path in self.files], original)

    def test_rollback_keeps_inherited_permissions(self):
        storage.save_capture_inventory(self.root, self.capture)
        original = [path.read_bytes() for path in self.files]
        replace = os.replace

        def fail_second_file(source, destination):
            if destination == self.files[1]:
                raise PermissionError("fixture: file in use")
            return replace(source, destination)

        with patch.object(storage.os, "replace", side_effect=fail_second_file):
            with self.assertRaises(storage.EditorError) as failure:
                storage.save_capture_inventory(self.root, self.capture)
            self.assertEqual(failure.exception.code, "capture_inventory_write")
        self.assertEqual([path.read_bytes() for path in self.files], original)
        for path in self.files:
            self.assertInherits(path)

    def test_repair_leaves_hard_links_custom_permissions_and_unrelated_files_alone(self):
        self._old_inventory()
        os.link(self.files[0], self.root / "linked.json")
        _protect(self.files[1], "(A;;FA;;;OW)(A;;FA;;;SY)")
        other = self.directory / "other.json"
        other.write_bytes(self.files[1].read_bytes())
        _protect(other, "(A;;FA;;;OW)(A;;FA;;;SY)(A;;FA;;;BA)")
        paths = [*self.files, other]
        before = [(_dacl(p), p.stat().st_ino) for p in paths]
        storage.repair_legacy_inventory(self.root)
        self.assertEqual([(_dacl(p), p.stat().st_ino) for p in paths], before)

    def test_repair_skips_invalid_and_scanned_snapshots_even_with_legacy_permissions(self):
        self._old_inventory()
        self.files[0].write_bytes(b"{}")
        scan = json.loads(self.files[1].read_bytes())
        self.files[1].write_bytes(json.dumps(dict(scan, source="scan")).encode())
        before = [(_dacl(p), p.read_bytes()) for p in self.files]
        storage.repair_legacy_inventory(self.root)
        self.assertEqual([(_dacl(p), p.read_bytes()) for p in self.files], before)
