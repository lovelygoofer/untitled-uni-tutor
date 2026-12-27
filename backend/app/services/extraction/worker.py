"""Run one parser in a separate process (docs/specs/file-ingestion.md section 8).

This is **process separation, not a security sandbox.** The worker runs as the same
user, with the same filesystem access. It contains crashes, hangs and memory blow-ups
so they cannot take down the API. Measures applied in the worker:

* ``spawn`` start method (the same on Windows, Linux and macOS);
* a wall-clock timeout, after which the process is killed (status ``failed``,
  warning ``timeout``);
* a memory limit (decision D-023, E9): ``RLIMIT_AS`` (address space) on Linux, and a
  Job Object with a per-process committed-memory limit on Windows. On those platforms
  the limit is required: if it cannot be applied, the worker does not parse and the
  extraction fails with ``memory_limit_unavailable``. Timeouts and size limits are not
  treated as a substitute. macOS enforces no limit (``RLIMIT_AS`` is accepted but not
  applied) and is not a supported platform for this target;
* best-effort network block: Python socket creation raises (native code could bypass
  it; none of the chosen parsers use the network);
* a fresh working directory per job, removed by the caller;
* least data: the worker receives one read-only file path, the limits and hints;
  never database access, settings or keys.

This module must stay light to import: the child process imports it on start.
"""

from __future__ import annotations

import multiprocessing
import os
import socket
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from multiprocessing.connection import Connection
from pathlib import Path
from typing import Any

from app.services.extraction.types import (
    FAILED,
    W_MALFORMED,
    W_MEMORY_LIMIT_UNAVAILABLE,
    W_TIMEOUT,
    W_WORKER_CRASHED,
    ExtractionLimits,
    ParseHints,
    ParseOutput,
    failure,
)


@dataclass(frozen=True)
class WorkerJob:
    kind: str
    path: str
    limits: ExtractionLimits
    hints: ParseHints
    memory_limit_mb: int
    work_dir: str


def _no_network(*_args: Any, **_kwargs: Any) -> Any:
    raise OSError("Network access is disabled in the parser worker.")


class _NoSocket(socket.socket):
    def __init__(self, *_args: Any, **_kwargs: Any) -> None:
        raise OSError("Network access is disabled in the parser worker.")


def _block_network() -> None:
    socket.socket = _NoSocket  # type: ignore[misc]
    socket.create_connection = _no_network  # type: ignore[assignment]
    socket.getaddrinfo = _no_network  # type: ignore[assignment]
    socket.socketpair = _no_network  # type: ignore[assignment]


_job_handle: Any = None  # Windows: keeps the Job Object open for the life of the worker


def _limit_memory_windows(limit: int) -> bool:
    """Put this process in a new Job Object capped at ``limit`` bytes of committed memory.

    Allocations past the cap fail (Python raises ``MemoryError``). Nested jobs need
    Windows 8 or later; on failure nothing is changed and False is returned.
    """
    import ctypes
    from ctypes import wintypes

    class IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]  # fmt: skip

    class BasicLimits(ctypes.Structure):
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

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", BasicLimits),
            ("IoInfo", IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    job_object_extended_limit_information = 9
    job_object_limit_process_memory = 0x00000100

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    kernel32.SetInformationJobObject.restype = wintypes.BOOL
    kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]  # fmt: skip
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        return False
    info = ExtendedLimits()
    info.BasicLimitInformation.LimitFlags = job_object_limit_process_memory
    info.ProcessMemoryLimit = limit
    if not kernel32.SetInformationJobObject(
        job, job_object_extended_limit_information, ctypes.byref(info), ctypes.sizeof(info)
    ) or not kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess()):
        kernel32.CloseHandle(job)
        return False
    global _job_handle
    _job_handle = job
    return True


def _limit_memory(megabytes: int) -> str | None:
    """Cap this process's memory. Returns the mechanism applied, or None if none was."""
    limit = megabytes * 1024 * 1024
    if sys.platform == "win32":
        return "job_object" if _limit_memory_windows(limit) else None
    if sys.platform == "darwin":
        return None  # RLIMIT_AS is accepted but not enforced on macOS
    try:
        import resource
    except ImportError:
        return None
    try:
        _soft, hard = resource.getrlimit(resource.RLIMIT_AS)
        if hard != resource.RLIM_INFINITY and hard < limit:
            limit = hard  # an existing, stricter hard limit stays in force
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    except (ValueError, OSError):
        return None
    return "rlimit_as"


def memory_limit_required() -> bool:
    """Linux and Windows must apply the memory limit before parsing (D-023, E9)."""
    return sys.platform.startswith("linux") or sys.platform == "win32"


def apply_memory_limit(megabytes: int) -> ParseOutput | None:
    """Apply the worker memory limit; a failed result if it is required but not applied."""
    mechanism = _limit_memory(megabytes)
    if mechanism is None and memory_limit_required():
        return failure(
            FAILED,
            W_MEMORY_LIMIT_UNAVAILABLE,
            "The parser memory limit could not be applied, so the file was not parsed.",
            limit="extraction_memory_limit_mb",
            max=megabytes,
            platform=sys.platform,
        )
    return None


def run_parser(job: WorkerJob) -> ParseOutput:
    """Parse in the current process. Unexpected parser errors become ``failed``."""
    from app.services.extraction.parsers import get_parser

    parser = get_parser(job.kind)
    if parser is None:  # the service only sends kinds that have a parser
        return failure(FAILED, W_MALFORMED, "No parser for this kind.")
    try:
        return parser.parse(Path(job.path), limits=job.limits, hints=job.hints)
    except MemoryError:
        return failure(FAILED, W_WORKER_CRASHED, "The parser ran out of memory.")
    except RecursionError:
        return failure(FAILED, W_MALFORMED, "The document is nested too deeply to parse.")
    except Exception as exc:  # a library choking on hostile or broken input
        return failure(
            FAILED, W_MALFORMED, "The parser could not read the file.", error=type(exc).__name__
        )


def _child_main(connection: Connection, job: WorkerJob) -> None:
    try:
        refused = apply_memory_limit(job.memory_limit_mb)
        if refused is not None:  # never parse without the required memory limit
            connection.send(refused)
            return
        _block_network()
        os.chdir(job.work_dir)
        output = run_parser(job)
        connection.send(output)
    except BaseException as exc:  # never let the child die silently if it can report
        try:
            connection.send(
                failure(
                    FAILED, W_WORKER_CRASHED, "The parser process failed.", error=type(exc).__name__
                )
            )
        except Exception:
            pass
    finally:
        connection.close()


def run_in_worker(
    job: WorkerJob, *, timeout_seconds: float, cancel_check: Callable[[], None] | None = None
) -> ParseOutput:
    """Run ``job`` in a fresh spawned process; kill it after ``timeout_seconds``."""
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=_child_main, args=(sender, job), daemon=True)
    process.start()
    sender.close()
    try:
        deadline = time.monotonic() + timeout_seconds
        while True:
            if cancel_check is not None:
                try:
                    cancel_check()
                except BaseException:
                    process.kill()
                    raise
            remaining = deadline - time.monotonic()
            if receiver.poll(max(0, min(remaining, 0.2) if cancel_check else remaining)):
                break
            if remaining > 0:
                continue
            process.kill()
            return failure(
                FAILED,
                W_TIMEOUT,
                f"Parsing took longer than {timeout_seconds:g} seconds and was stopped.",
                limit="extraction_timeout_seconds",
                max=timeout_seconds,
            )
        try:
            result = receiver.recv()
        except (EOFError, OSError):
            process.join(5)
            return failure(
                FAILED,
                W_WORKER_CRASHED,
                "The parser process stopped unexpectedly.",
                exit_code=process.exitcode,
            )
        if not isinstance(result, ParseOutput):
            return failure(FAILED, W_WORKER_CRASHED, "The parser process sent an invalid result.")
        return result
    finally:
        receiver.close()
        process.join(5)
        if process.is_alive():
            process.kill()
            process.join(5)
        process.close()
