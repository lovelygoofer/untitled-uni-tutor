"""Run one parser in a separate process (docs/specs/file-ingestion.md section 8).

This is **process separation, not a security sandbox.** The worker runs as the same
user, with the same filesystem access. It contains crashes, hangs and memory blow-ups
so they cannot take down the API. Measures applied in the worker:

* ``spawn`` start method (the same on Windows, Linux and macOS);
* a wall-clock timeout, after which the process is killed (status ``failed``,
  warning ``timeout``);
* an address-space limit (``RLIMIT_AS``) on Linux/macOS; none on Windows;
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
from dataclasses import dataclass
from multiprocessing.connection import Connection
from pathlib import Path
from typing import Any

from app.services.extraction.types import (
    FAILED,
    W_MALFORMED,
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


def _limit_memory(megabytes: int) -> None:
    try:
        import resource  # POSIX only
    except ImportError:  # Windows: no portable mechanism; page/size limits apply instead
        return
    limit = megabytes * 1024 * 1024
    try:
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    except (ValueError, OSError):
        pass  # e.g. the hard limit is already lower; keep the stricter one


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
        _limit_memory(job.memory_limit_mb)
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


def run_in_worker(job: WorkerJob, *, timeout_seconds: float) -> ParseOutput:
    """Run ``job`` in a fresh spawned process; kill it after ``timeout_seconds``."""
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=_child_main, args=(sender, job), daemon=True)
    process.start()
    sender.close()
    try:
        if not receiver.poll(timeout_seconds):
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
