"""Module-level job stand-ins for the child process (spawn pickles by name; see process_job.py)."""
import os
import signal


def ok(path, recording_id, dsn, on_progress, recording_date):
    on_progress("decoding", 1, 2)
    on_progress("storing", 2, 2)
    return {"raw_records": 2}


def die_137(path, recording_id, dsn, on_progress, recording_date):
    os._exit(137)


def kill_9(path, recording_id, dsn, on_progress, recording_date):
    os.kill(os.getpid(), signal.SIGKILL)


def value_error(path, recording_id, dsn, on_progress, recording_date):
    raise ValueError("Bad file /x/y/z.pcap")


def other_error(path, recording_id, dsn, on_progress, recording_date):
    raise KeyError("secret")


def exit_zero_silently(path, recording_id, dsn, on_progress, recording_date):
    os._exit(0)
