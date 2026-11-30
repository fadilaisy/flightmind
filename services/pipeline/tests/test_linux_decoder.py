"""Linux decoder check: the directly-run asterix binary must produce the same JSON as the
Cygwin build that produced fixtures/adsb_sample_500.decoded.jsonl.

Skipped unless FLIGHTMIND_ASTERIX_BIN is set (and FLIGHTMIND_ASTERIX_CONFIG, which decode_blocks
needs). Build the decoder with services/pipeline/scripts/build_asterix.sh.
"""

import json
import os
import sys
from pathlib import Path

import pytest

from flightmind_pipeline.pcap_source import decode_blocks

pytestmark = [
    pytest.mark.skipif(
        os.environ.get("FLIGHTMIND_ASTERIX_BIN") is None,
        reason="FLIGHTMIND_ASTERIX_BIN is not set: Linux decoder test skipped",
    ),
    pytest.mark.skipif(
        sys.platform == "win32",
        reason="the direct-binary path is used on non-Windows systems only",
    ),
]

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures"
PCAP = FIXTURES / "adsb_sample_500.pcap"
JSONL = FIXTURES / "adsb_sample_500.decoded.jsonl"


def test_decoded_blocks_equal_the_committed_fixture_line_by_line() -> None:
    expected = [json.loads(line) for line in JSONL.read_text(encoding="utf-8").splitlines() if line]
    actual = list(decode_blocks(PCAP))
    assert len(actual) == len(expected)
    for number, (got, want) in enumerate(zip(actual, expected, strict=True), start=1):
        assert got == want, f"block {number} differs from the fixture"


def test_missing_config_variable_is_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FLIGHTMIND_ASTERIX_CONFIG")
    with pytest.raises(KeyError, match="FLIGHTMIND_ASTERIX_CONFIG"):
        next(decode_blocks(PCAP))