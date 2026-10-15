"""Trusted-worker process control, not a sandbox."""
import ctypes
import os
from pathlib import Path
import signal
import subprocess
import time


class TerminationError(RuntimeError):
    pass


class ProcessTree:
    def __init__(self):
        self.process = None
        self.job = None

    def start(self, payload_path):
        if os.name not in ("posix", "nt"):
            raise RuntimeError("Unsupported platform")
        env = {k: os.environ[k] for k in ("PATH", "PYTHONPATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG") if k in os.environ}
        env["PYTHONNOUSERSITE"] = "1"
        self.process = subprocess.Popen([os.sys.executable, "-m", "sam.runtime.worker", str(payload_path)],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=(os.name == "posix"), env=env)
        try:
            if os.name == "nt":
                self._assign_job()
            self.process.stdin.write(b"GO"); self.process.stdin.close()
        except BaseException:
            # No GO was sent if setup failed; bootstrap has not imported a handler.
            if self.process.poll() is None:
                self.process.kill()
            self.stop()
            raise

    def _assign_job(self):
        from ctypes import wintypes as w
        c = ctypes
        class Basic(c.Structure):
            _fields_ = [("pt", c.c_int64), ("jt", c.c_int64), ("flags", w.DWORD),
                ("minws", c.c_size_t), ("maxws", c.c_size_t), ("limit", w.DWORD),
                ("affinity", c.c_size_t), ("priority", w.DWORD), ("scheduling", w.DWORD)]
        class IO(c.Structure):
            _fields_ = [(str(i), c.c_uint64) for i in range(6)]
        class Extended(c.Structure):
            _fields_ = [("basic", Basic), ("io", IO)] + [(name, c.c_size_t) for name in ("pm", "jm", "pp", "pj")]
        class Accounting(c.Structure):
            _fields_ = [(str(i), c.c_int64) for i in range(4)] + [(name, w.DWORD) for name in ("faults", "total", "active", "terminated")]
        self.accounting = Accounting
        self.kernel = c.WinDLL("kernel32", use_last_error=True)
        signatures = {
            "CreateJobObjectW": ([c.c_void_p, w.LPCWSTR], w.HANDLE),
            "SetInformationJobObject": ([w.HANDLE, c.c_int, c.c_void_p, w.DWORD], w.BOOL),
            "AssignProcessToJobObject": ([w.HANDLE, w.HANDLE], w.BOOL),
            "TerminateJobObject": ([w.HANDLE, w.UINT], w.BOOL),
            "QueryInformationJobObject": ([w.HANDLE, c.c_int, c.c_void_p, w.DWORD, c.c_void_p], w.BOOL),
            "CloseHandle": ([w.HANDLE], w.BOOL)}
        for name, (args, result) in signatures.items():
            fn = getattr(self.kernel, name); fn.argtypes = args; fn.restype = result
        self.job = self.kernel.CreateJobObjectW(None, None)
        self._check(self.job)
        limits = Extended(); limits.basic.flags = 0x2000
        self._check(self.kernel.SetInformationJobObject(self.job, 9, c.byref(limits), c.sizeof(limits)))
        self._check(self.kernel.AssignProcessToJobObject(self.job, int(self.process._handle)))

    def _check(self, ok):
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())

    def _group_active(self):
        pid = self.process.pid
        if Path("/proc/self/stat").exists():
            for path in Path("/proc").glob("[0-9]*/stat"):
                try:
                    values = path.read_text().rsplit(")", 1)[1].split()
                    if int(values[2]) == pid and values[0] not in ("Z", "X"):
                        return True
                except FileNotFoundError:
                    continue
            return False
        try:
            os.killpg(pid, 0); return True
        except ProcessLookupError:
            return False

    def stop(self, timeout=5):
        if self.process is None:
            return
        try:
            if os.name == "nt" and self.job:
                self._check(self.kernel.TerminateJobObject(self.job, 1))
            elif os.name == "posix":
                try:
                    os.killpg(self.process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            elif self.process.poll() is None:
                self.process.kill()
            self.process.wait(timeout=timeout)
            deadline = time.monotonic() + timeout
            while True:
                if os.name == "nt" and self.job:
                    info = self.accounting()
                    self._check(self.kernel.QueryInformationJobObject(self.job, 1, ctypes.byref(info), ctypes.sizeof(info), None))
                    active = info.active != 0
                else:
                    active = os.name == "posix" and self._group_active()
                if not active:
                    break
                if time.monotonic() >= deadline:
                    raise TerminationError("Descendants remain active")
                time.sleep(.01)
            if self.process.stdin and not self.process.stdin.closed:
                self.process.stdin.close()
            if self.job:
                self._check(self.kernel.CloseHandle(self.job)); self.job = None
        except Exception as error:
            raise TerminationError("Could not establish worker-tree termination") from error
