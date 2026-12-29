"""Run a program so that it and every process it started can be stopped."""

import contextlib
import os
import subprocess
import sys
import threading
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import IO

# How long killed processes get to disappear.
_KILL_SECONDS = 5.0
_POLL_SECONDS = 0.02


def _wait(
    process: subprocess.Popen[bytes],
    deadline: float,
    stop: threading.Event | None = None,
) -> int | None:
    # Short waits: on Windows a long one holds back KeyboardInterrupt.
    while (code := process.poll()) is None and time.monotonic() < deadline:
        if stop is not None and stop.is_set():
            break
        time.sleep(_POLL_SECONDS)
    return code


if sys.platform == "win32":
    # A job object holds the program and all its descendants, also those whose
    # parent has already exited.
    import ctypes
    from ctypes import wintypes

    _CREATE_SUSPENDED = 0x00000004
    _CREATE_NEW_PROCESS_GROUP = 0x00000200
    _KILL_ON_JOB_CLOSE = 0x00002000
    _PROCESS_IDS = 3
    _SYNCHRONIZE = 0x00100000
    _EXTENDED_LIMITS = 9

    class _BasicLimits(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", wintypes.LARGE_INTEGER),
            ("PerJobUserTimeLimit", wintypes.LARGE_INTEGER),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _BasicLimits),
            ("IoInfo", ctypes.c_ulonglong * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    class _ProcessIds(ctypes.Structure):
        _fields_ = [
            ("NumberOfAssignedProcesses", wintypes.DWORD),
            ("NumberOfProcessIdsInList", wintypes.DWORD),
            ("ProcessIdList", ctypes.c_size_t * 1024),
        ]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _ntdll = ctypes.WinDLL("ntdll")
    _kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    _kernel32.QueryInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.c_void_p,
    ]
    _kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    _ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]

    def _check(ok: int | None) -> None:
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())

    def _kill(job: int) -> None:
        """Terminate the job and wait until its processes are gone."""
        ids = _ProcessIds()
        _check(
            _kernel32.QueryInformationJobObject(
                job, _PROCESS_IDS, ctypes.byref(ids), ctypes.sizeof(ids), None
            )
        )
        # The job's own count drops before a process has closed its files; the
        # process handle is signalled after that.
        handles = [
            _kernel32.OpenProcess(_SYNCHRONIZE, False, pid)
            for pid in ids.ProcessIdList[: ids.NumberOfProcessIdsInList]
        ]
        _kernel32.TerminateJobObject(job, 1)
        give_up = time.monotonic() + _KILL_SECONDS
        for handle in filter(None, handles):
            left = max(0, int((give_up - time.monotonic()) * 1000))
            _kernel32.WaitForSingleObject(handle, left)
            _kernel32.CloseHandle(handle)

    def run(
        command: Sequence[str],
        *,
        cwd: Path,
        env: Mapping[str, str],
        stdin: int | IO[bytes],
        stdout: IO[bytes],
        stderr: int | IO[bytes],
        deadline: float,
        stop: threading.Event | None = None,
    ) -> int | None:
        """The exit code, or None when `deadline` (`time.monotonic`) passed or
        `stop` was set.

        No process started by the program is left running. With `stop`, only the
        caller ends the program: Ctrl+C in the console does not reach it.
        """
        job = _kernel32.CreateJobObjectW(None, None)
        _check(job)
        try:
            limits = _ExtendedLimits()
            limits.BasicLimitInformation.LimitFlags = _KILL_ON_JOB_CLOSE
            _check(
                _kernel32.SetInformationJobObject(
                    job,
                    _EXTENDED_LIMITS,
                    ctypes.byref(limits),
                    ctypes.sizeof(limits),
                )
            )
            # Suspended until it is in the job, so no child can start outside.
            flags = _CREATE_SUSPENDED
            if stop is not None:
                flags |= _CREATE_NEW_PROCESS_GROUP
            process = subprocess.Popen(
                command,
                cwd=cwd,
                env=env,
                stdin=stdin,
                stdout=stdout,
                stderr=stderr,
                creationflags=flags,
            )
            try:
                handle = int(process._handle)  # type: ignore[attr-defined]
                _check(_kernel32.AssignProcessToJobObject(job, handle))
                _ntdll.NtResumeProcess(handle)
                if stop is None:
                    return _wait(process, deadline)
                return _wait(process, deadline, stop)
            finally:
                _kill(job)
                process.kill()  # in case it never got into the job
                process.wait()
        finally:
            _kernel32.CloseHandle(job)

else:
    import signal
    import uuid

    # Inherited by descendants. It finds those that left the process group, as
    # commands started by Claude Code's shell tool do. Each run has a variable of
    # its own, so a run within a run keeps the outer one's.
    _MARKER = "CONTENT_FACTORY_RUN"

    def _marked(entry: bytes) -> list[int]:
        found = []
        for directory in Path("/proc").iterdir():
            if not directory.name.isdigit():
                continue
            try:
                environment = (directory / "environ").read_bytes()
            except OSError:  # gone, or another user's
                continue
            if entry in environment.split(b"\0"):
                found.append(int(directory.name))
        return found

    def _kill(group: int, entry: bytes) -> None:
        give_up = time.monotonic() + _KILL_SECONDS
        while True:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(group, signal.SIGKILL)
            found = _marked(entry)
            for pid in found:
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.kill(pid, signal.SIGKILL)
            if not found or time.monotonic() >= give_up:
                return
            time.sleep(_POLL_SECONDS)

    def run(
        command: Sequence[str],
        *,
        cwd: Path,
        env: Mapping[str, str],
        stdin: int | IO[bytes],
        stdout: IO[bytes],
        stderr: int | IO[bytes],
        deadline: float,
        stop: threading.Event | None = None,
    ) -> int | None:
        """The exit code, or None when `deadline` (`time.monotonic`) passed or
        `stop` was set.

        No process started by the program is left running. With `stop`, only the
        caller ends the program: Ctrl+C in the console does not reach it.
        """
        marker = f"{_MARKER}_{uuid.uuid4().hex}"
        process = subprocess.Popen(
            command,
            cwd=cwd,
            env={**env, marker: "1"},
            stdin=stdin,
            stdout=stdout,
            stderr=stderr,
            start_new_session=True,
        )
        try:
            if stop is None:
                return _wait(process, deadline)
            return _wait(process, deadline, stop)
        finally:
            _kill(process.pid, f"{marker}=1".encode())
            process.wait()
