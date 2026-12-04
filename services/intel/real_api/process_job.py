"""Run the pipeline job in a child process, so a crash or out-of-memory kill fails one recording only.

The child is started with the "spawn" method and talks to the API over a one-way pipe:

    ("progress", stage, done, total)   forwarded to the caller's on_progress
    ("done", report)                   the job's report dict
    ("error", kind, text, traceback)   a Python exception raised by the job

If the pipe closes with neither "done" nor "error", the child died (killed by a signal or
exited without a Python error) and the caller gets a RuntimeError with OOM_ERROR.

Stdlib only, and no work at import time: the spawned child imports this module first.
"""
import importlib
import logging
import multiprocessing
import traceback
from datetime import date
from typing import Any, Callable, Optional

log = logging.getLogger("flightmind.uploads")

OOM_ERROR = "Processing ran out of memory on this server. Try a smaller recording."
NOT_INSTALLED = "The pipeline job (run_recording, SCRUM-63) is not installed on this server."
POLL_SECONDS = 0.5


def _resolve(target: str) -> Callable[..., dict]:
    """`module:attr` to the function it names."""
    module, _, attr = target.partition(":")
    try:
        return getattr(importlib.import_module(module), attr)
    except (ImportError, AttributeError):
        raise RuntimeError(NOT_INSTALLED) from None


def child_main(conn: Any, target: str, path: str, recording_id: str, dsn: str, recording_date: Optional[date]) -> None:
    """Entry point of the child process. Module-level so that spawn can pickle it by name."""
    try:
        run = _resolve(target)

        def on_progress(stage: str, done: int, total: int) -> None:
            conn.send(("progress", stage, done, total))

        report = run(path, recording_id, dsn, on_progress, recording_date)
        conn.send(("done", report))
    except Exception as exc:
        kind = "ValueError" if isinstance(exc, ValueError) else "RuntimeError" if isinstance(exc, RuntimeError) else "other"
        try:
            conn.send(("error", kind, str(exc), traceback.format_exc()))
        except Exception:  # the pipe is gone; the parent will see the child exit
            pass
        raise SystemExit(1)
    finally:
        conn.close()


def run_in_child(
    target: str,
    path: str,
    recording_id: str,
    dsn: str,
    recording_date: Optional[date],
    on_progress: Callable[[str, int, int], None],
) -> dict:
    ctx = multiprocessing.get_context("spawn")
    recv, send = ctx.Pipe(duplex=False)
    proc = ctx.Process(target=child_main, args=(send, target, path, recording_id, dsn, recording_date), daemon=True)
    outcome: Optional[tuple] = None
    try:
        proc.start()
        send.close()  # only the child holds the write end now, so its death shows up as EOF
        while outcome is None:
            if not recv.poll(POLL_SECONDS):
                continue
            try:
                message = recv.recv()
            except (EOFError, OSError):
                break
            if message[0] == "progress":
                on_progress(message[1], message[2], message[3])
            else:
                outcome = message
        proc.join()
    finally:
        if proc.is_alive():
            proc.kill()
            proc.join()
        recv.close()
        send.close()
    if outcome is not None and outcome[0] == "done":
        return outcome[1]
    if outcome is not None and outcome[0] == "error":
        _, kind, text, tb = outcome
        log.error("the processing child of %s failed:\n%s", recording_id, tb)
        if kind == "ValueError":
            raise ValueError(text)
        if kind == "RuntimeError":
            raise RuntimeError(text)
        raise Exception(text)
    if proc.exitcode:  # negative: killed by a signal; positive: exited without a Python error
        log.error("the processing child of %s died with exit code %s", recording_id, proc.exitcode)
        raise RuntimeError(OOM_ERROR)
    raise Exception("the processing child ended without a result")
