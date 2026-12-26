"""Restore directory inheritance on files produced by the old 0700 staging folder."""
from __future__ import annotations

import ctypes as c
from ctypes import wintypes as w
import msvcrt
import os
from pathlib import Path
import stat


_kernel = c.WinDLL("kernel32", use_last_error=True)
_security = c.WinDLL("advapi32", use_last_error=True)
_kernel.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
_kernel.CreateFileW.restype = w.HANDLE
_kernel.CloseHandle.argtypes = [w.HANDLE]
_kernel.LocalFree.argtypes = [w.LPVOID]
_kernel.LocalFree.restype = w.LPVOID
_security.GetSecurityInfo.argtypes = [w.HANDLE, w.DWORD, w.DWORD, w.LPVOID, w.LPVOID,
                                      c.POINTER(w.LPVOID), w.LPVOID, c.POINTER(w.LPVOID)]
_security.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [
    w.LPVOID, w.DWORD, w.DWORD, c.POINTER(w.LPWSTR), w.LPVOID,
]
_security.SetSecurityInfo.argtypes = [w.HANDLE, w.DWORD, w.DWORD, w.LPVOID, w.LPVOID, w.LPVOID, w.LPVOID]

_SE_FILE_OBJECT = 1
_DACL = 4
_UNPROTECTED_DACL = 0x20000000
_GENERIC_READ = 0x80000000
_WRITE_DAC = 0x40000
_OPEN_REPARSE_POINT = 0x00200000


def _legacy_acl(descriptor):
    # CPython's 0700 ACL grants full access only to owner rights, SYSTEM and
    # Administrators. Refuse any additional entry, including an explicit deny.
    text = w.LPWSTR()
    if not _security.ConvertSecurityDescriptorToStringSecurityDescriptorW(
            descriptor, 1, _DACL, c.byref(text), None):
        raise c.WinError(c.get_last_error())
    try:
        flags, *entries = text.value.split("(")
        return (flags in {"D:", "D:P", "D:AI", "D:PAI"}
                and sorted(entries) == ["A;;FA;;;BA)", "A;;FA;;;OW)", "A;;FA;;;SY)"])
    finally:
        _kernel.LocalFree(text)


def restore_inheritance(path: Path, validate):
    """Check both the content and the ACL on the same non-replaceable handle."""
    # FILE_SHARE_READ, OPEN_EXISTING. Do not follow a substituted reparse point.
    handle = _kernel.CreateFileW(str(path), _GENERIC_READ | _WRITE_DAC, 1, None, 3,
                                 _OPEN_REPARSE_POINT, None)
    if handle == w.HANDLE(-1).value:
        raise c.WinError(c.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except OSError:
        _kernel.CloseHandle(handle)
        raise
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            return False
        acl, descriptor = w.LPVOID(), w.LPVOID()
        error = _security.GetSecurityInfo(handle, _SE_FILE_OBJECT, _DACL, None, None,
                                          c.byref(acl), None, c.byref(descriptor))
        if error:
            raise c.WinError(error)
        try:
            if not acl or not _legacy_acl(descriptor) or not validate(stream, info.st_size):
                return False
            # Keep the existing owner and ACEs. Windows adds the inheritable
            # entries from Inventory, without rewriting a byte of the snapshot.
            error = _security.SetSecurityInfo(handle, _SE_FILE_OBJECT, _DACL | _UNPROTECTED_DACL,
                                              None, None, acl, None)
            if error:
                raise c.WinError(error)
            return True
        finally:
            _kernel.LocalFree(descriptor)
