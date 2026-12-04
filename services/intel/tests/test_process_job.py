"""The pipeline job in a child process (process_job.py). No database needed."""
import sys

import pytest

from real_api import process_job, uploads
from real_api.process_job import OOM_ERROR, run_in_child


def run(name, seen=None):
    progress = (lambda *a: seen.append(a)) if seen is not None else (lambda *a: None)
    return run_in_child(f"child_runners:{name}", "/tmp/x.pcap", "ra1", "dsn", None, progress)


def test_success_returns_the_report_and_forwards_progress_in_order():
    seen = []
    assert run("ok", seen) == {"raw_records": 2}
    assert seen == [("decoding", 1, 2), ("storing", 2, 2)]


def test_exit_137_is_the_out_of_memory_failure():
    with pytest.raises(RuntimeError) as err:
        run("die_137")
    assert str(err.value) == OOM_ERROR


@pytest.mark.skipif(sys.platform == "win32", reason="no SIGKILL on Windows")
def test_sigkill_is_the_out_of_memory_failure():
    with pytest.raises(RuntimeError) as err:
        run("kill_9")
    assert str(err.value) == OOM_ERROR


def test_value_error_keeps_its_type_and_reads_as_one_sentence():
    with pytest.raises(ValueError) as err:
        run("value_error")
    assert uploads.one_sentence(err.value) == "Bad file z.pcap."


def test_other_errors_show_the_generic_sentence():
    with pytest.raises(Exception) as err:
        run("other_error")
    assert uploads.one_sentence(err.value) == uploads.GENERIC_ERROR


def test_exit_zero_without_a_result_is_a_failure():
    with pytest.raises(Exception) as err:
        run("exit_zero_silently")
    assert str(err.value) != OOM_ERROR


def test_unknown_target_is_a_runtime_error():
    with pytest.raises(RuntimeError, match="not installed"):
        run_in_child("no_such_module:f", "/tmp/x", "ra1", "dsn", None, lambda *a: None)
