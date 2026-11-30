"""End to end on the shipped sample recording: decode, detect, compress, store.

Needs the decoder (FLIGHTMIND_ASTERIX_BIN, FLIGHTMIND_ASTERIX_CONFIG on Linux) and a database
(FLIGHTMIND_TEST_DSN). Skipped otherwise. web/public/samples/README.md says the file holds one
holding (DEMO102), one go-around (DEMO103) and one squawk 7700 (DEMO104), and nothing else.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest

from flightmind_pipeline import run_recording

TEST_DSN = os.environ.get("FLIGHTMIND_TEST_DSN")

pytestmark = pytest.mark.skipif(
    os.environ.get("FLIGHTMIND_ASTERIX_BIN") is None or TEST_DSN is None,
    reason="FLIGHTMIND_ASTERIX_BIN and FLIGHTMIND_TEST_DSN are not both set: end-to-end test skipped",
)

SAMPLE = Path(__file__).resolve().parents[3] / "web" / "public" / "samples" / "flightmind-sample-cat021.pcap"
REC = "sample-e2e-test"
EXPECTED = {
    ("holding", "DEMO102"),
    ("go_around", "DEMO103"),
    ("squawk_7700", "DEMO104"),
}


def _delete_rows(conn: psycopg.Connection) -> None:
    conn.rollback()
    conn.execute("DELETE FROM telemetry WHERE left(raw_ref, length(%s) + 1) = %s || ':'", (REC, REC))
    conn.execute(
        "DELETE FROM events WHERE cardinality(raw_refs) > 0 "
        "AND left(raw_refs[1], length(%s) + 1) = %s || ':'",
        (REC, REC),
    )
    conn.execute("DELETE FROM recording_files WHERE id = %s", (REC,))
    conn.commit()


@pytest.fixture
def conn() -> Iterator[psycopg.Connection]:
    assert TEST_DSN is not None
    with psycopg.connect(TEST_DSN) as connection:
        _delete_rows(connection)
        yield connection
        _delete_rows(connection)


def test_sample_recording_stores_exactly_the_three_documented_events(conn: psycopg.Connection) -> None:
    assert TEST_DSN is not None
    run_recording(SAMPLE, REC, TEST_DSN)
    rows = conn.execute(
        "SELECT type, callsign FROM events WHERE cardinality(raw_refs) > 0 "
        "AND left(raw_refs[1], length(%s) + 1) = %s || ':' ORDER BY type",
        (REC, REC),
    ).fetchall()
    assert len(rows) == 3, rows
    assert set(rows) == EXPECTED