"""Filesystem timestamp capture and restoration (including Windows creation time)."""
from dataclasses import dataclass
import os


@dataclass(frozen=True)
class FileDates:
    accessed_ns: int
    modified_ns: int
    created_ns: int | None

    @classmethod
    def capture(cls, path):
        info = path.stat()
        return cls(info.st_atime_ns, info.st_mtime_ns,
                   getattr(info, 'st_birthtime_ns', None))

    def to_dict(self):
        return {
            'accessed_ns': self.accessed_ns,
            'modified_ns': self.modified_ns,
            'created_ns': self.created_ns,
        }

    @classmethod
    def from_dict(cls, data):
        if not data:
            return None
        return cls(int(data['accessed_ns']), int(data['modified_ns']),
                   int(data['created_ns']) if data.get('created_ns') is not None else None)

    def restore(self, path):
        if os.name != 'nt':
            os.utime(path, ns=(self.accessed_ns, self.modified_ns))
            return
        # utime cannot restore Windows creation time. Set all three FILETIMEs
        # on a closed output file before replacing the original atomically.
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
            wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        kernel.CreateFileW.restype = wintypes.HANDLE
        kernel.SetFileTime.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.FILETIME),
            ctypes.POINTER(wintypes.FILETIME), ctypes.POINTER(wintypes.FILETIME)]
        kernel.SetFileTime.restype = wintypes.BOOL
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle.restype = wintypes.BOOL

        def filetime(ns):
            ticks = ns // 100 + 116444736000000000
            return wintypes.FILETIME(ticks & 0xffffffff, ticks >> 32)

        created = filetime(self.created_ns) if self.created_ns is not None else None
        accessed, modified = filetime(self.accessed_ns), filetime(self.modified_ns)
        handle = kernel.CreateFileW(str(path.resolve()), 0x100, 7, None, 3, 0, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not kernel.SetFileTime(handle, ctypes.byref(created) if created else None,
                                      ctypes.byref(accessed), ctypes.byref(modified)):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            kernel.CloseHandle(handle)
