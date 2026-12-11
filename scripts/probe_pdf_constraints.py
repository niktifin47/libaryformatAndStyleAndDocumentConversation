"""Verify timeout and process-memory limits used for isolated PDF benchmarks."""

from __future__ import annotations

import argparse
import ctypes
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

MIB = 1024 * 1024
_windows_job: int | None = None


def _output_text(output: str | bytes | None) -> str:
    if isinstance(output, bytes):
        return output.decode(errors="replace").strip()
    return (output or "").strip()


def _apply_windows_memory_limit(limit_bytes: int) -> None:
    global _windows_job
    from ctypes import wintypes

    class IoCounters(ctypes.Structure):
        _fields_ = [
            (name, ctypes.c_ulonglong)
            for name in (
                "ReadOperationCount",
                "WriteOperationCount",
                "OtherOperationCount",
                "ReadTransferCount",
                "WriteTransferCount",
                "OtherTransferCount",
            )
        ]

    class BasicLimitInformation(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong),
            ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class ExtendedLimitInformation(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", BasicLimitInformation),
            ("IoInfo", IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = (
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.POINTER(ExtendedLimitInformation),
        wintypes.DWORD,
    )
    kernel32.SetInformationJobObject.restype = wintypes.BOOL
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    kernel32.AssignProcessToJobObject.restype = wintypes.BOOL

    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())

    limits = ExtendedLimitInformation()
    limits.BasicLimitInformation.LimitFlags = 0x100 | 0x2000
    limits.ProcessMemoryLimit = limit_bytes
    if not kernel32.SetInformationJobObject(
        job, 9, ctypes.byref(limits), ctypes.sizeof(limits)
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    if not kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess()):
        raise ctypes.WinError(ctypes.get_last_error())

    _windows_job = job


def apply_memory_limit(limit_bytes: int) -> None:
    if sys.platform == "win32":
        _apply_windows_memory_limit(limit_bytes)
        return

    import resource

    address_space_limit = getattr(resource, "RLIMIT_AS", None)
    if address_space_limit is None:
        raise NotImplementedError("resource.RLIMIT_AS is unavailable on this platform")
    _, hard_limit = resource.getrlimit(address_space_limit)
    effective_limit = (
        limit_bytes
        if hard_limit == resource.RLIM_INFINITY
        else min(limit_bytes, hard_limit)
    )
    resource.setrlimit(address_space_limit, (effective_limit, effective_limit))


def run_timeout_worker(delay_seconds: float) -> int:
    time.sleep(delay_seconds)
    print(json.dumps({"outcome": "completed_before_timeout"}))
    return 0


def run_memory_worker(limit_mib: int, allocation_mib: int) -> int:
    try:
        apply_memory_limit(limit_mib * MIB)
    except (ImportError, NotImplementedError, OSError, ValueError) as error:
        print(
            json.dumps(
                {
                    "outcome": "memory_limit_setup_failed",
                    "platform": sys.platform,
                    "memory_limit_mib": limit_mib,
                    "allocation_mib": allocation_mib,
                    "error": f"{type(error).__name__}: {error}",
                }
            ),
            flush=True,
        )
        return 2
    try:
        allocation = bytearray(allocation_mib * MIB)
        allocation[0] = 1
        allocation[-1] = 1
    except MemoryError:
        print(
            json.dumps(
                {
                    "outcome": "memory_limit_rejected_allocation",
                    "platform": sys.platform,
                    "memory_limit_mib": limit_mib,
                    "allocation_mib": allocation_mib,
                }
            ),
            flush=True,
        )
        return 0

    print(
        json.dumps(
            {
                "outcome": "memory_limit_not_reached",
                "platform": sys.platform,
                "memory_limit_mib": limit_mib,
                "allocation_mib": allocation_mib,
            }
        ),
        flush=True,
    )
    return 1


def run_timeout_probe(timeout_seconds: float, delay_seconds: float) -> dict[str, Any]:
    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--worker",
        "timeout",
        "--delay-seconds",
        str(delay_seconds),
    ]
    started = time.perf_counter()
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        stdout, stderr = process.communicate(timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        if process.poll() is None:
            process.terminate()
        stdout, stderr = process.communicate()
        return {
            "outcome": "timeout_terminated_worker",
            "configured_timeout_seconds": timeout_seconds,
            "worker_delay_seconds": delay_seconds,
            "observed_seconds": round(time.perf_counter() - started, 6),
            "worker_returncode": process.returncode,
            "worker_stdout": stdout.strip(),
            "worker_stderr": stderr.strip(),
        }
    return {
        "outcome": "worker_completed_before_timeout",
        "configured_timeout_seconds": timeout_seconds,
        "worker_delay_seconds": delay_seconds,
        "observed_seconds": round(time.perf_counter() - started, 6),
        "worker_returncode": process.returncode,
        "worker_stdout": stdout.strip(),
        "worker_stderr": stderr.strip(),
    }


def run_memory_probe(limit_mib: int, allocation_mib: int) -> dict[str, Any]:
    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--worker",
        "memory",
        "--memory-limit-mib",
        str(limit_mib),
        "--allocation-mib",
        str(allocation_mib),
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    except subprocess.TimeoutExpired as error:
        return {
            "outcome": "memory_limited_worker_timed_out",
            "platform": sys.platform,
            "memory_limit_mib": limit_mib,
            "allocation_mib": allocation_mib,
            "worker_stdout": _output_text(error.stdout),
            "worker_stderr": _output_text(error.stderr),
        }
    if result.returncode == 0:
        return json.loads(result.stdout)
    if result.stdout:
        output = json.loads(result.stdout)
        if output.get("outcome") == "memory_limit_setup_failed":
            return output
    return {
        "outcome": "memory_limited_worker_terminated",
        "platform": sys.platform,
        "memory_limit_mib": limit_mib,
        "allocation_mib": allocation_mib,
        "worker_returncode": result.returncode,
        "worker_stdout": result.stdout.strip(),
        "worker_stderr": result.stderr.strip(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", choices=("timeout", "memory"))
    parser.add_argument("--timeout-seconds", type=float, default=0.05)
    parser.add_argument("--delay-seconds", type=float, default=2.0)
    parser.add_argument("--memory-limit-mib", type=int, default=192)
    parser.add_argument("--allocation-mib", type=int, default=384)
    args = parser.parse_args()

    if args.worker == "timeout":
        return run_timeout_worker(args.delay_seconds)
    if args.worker == "memory":
        return run_memory_worker(args.memory_limit_mib, args.allocation_mib)
    if args.timeout_seconds <= 0 or args.delay_seconds <= 0:
        parser.error("--timeout-seconds and --delay-seconds must be positive")
    if args.memory_limit_mib <= 0 or args.allocation_mib <= args.memory_limit_mib:
        parser.error("--allocation-mib must be greater than --memory-limit-mib")

    print(
        json.dumps(
            {
                "platform": sys.platform,
                "timeout": run_timeout_probe(args.timeout_seconds, args.delay_seconds),
                "memory": run_memory_probe(args.memory_limit_mib, args.allocation_mib),
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
