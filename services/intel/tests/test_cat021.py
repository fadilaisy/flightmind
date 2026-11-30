"""The CAT021 FSPEC reader (SCRUM-68) against the reference decoder's output."""
import json
import re
from datetime import datetime, timezone

import pytest

from real_api import cat021
from realdb import FIXTURE_JSONL


def block_of(record: bytes) -> bytes:
    return bytes([21]) + (len(record) + 3).to_bytes(2, "big") + record


def test_items_match_the_reference_decoder_for_every_fixture_record():
    lines = [json.loads(line) for line in FIXTURE_JSONL.read_text(encoding="utf-8").splitlines() if line]
    assert len(lines) == 500
    for entry in lines:
        record = bytes.fromhex(entry["hexdata"])  # starts at the FSPEC, no block header
        items, sac_sic = cat021.items_of_block(block_of(record))
        expected = {k for k in entry["CAT021"] if re.fullmatch(r"I\d{3}", k)}
        assert items == expected, entry["id"]
        if "I010" in expected:
            i010 = entry["CAT021"]["I010"]
            assert sac_sic == (i010["SAC"], i010["SIC"])
        else:
            assert sac_sic is None


def test_two_octet_fspec():
    # FSPEC 0xC1 0x20: FRN 1, 2 and FX; octet 2 covers FRN 8-14 and 0x20 is its third bit, FRN 10 (I151).
    items, sac_sic = cat021.items_of_block(block_of(bytes([0xC1, 0x20, 0x32, 0xC9, 0x00])))
    assert items == {"I010", "I040", "I151"}
    assert sac_sic == (0x32, 0xC9)


def test_three_octet_fspec_and_item_without_i010():
    # 0x01 (FX only), 0x01 (FX only), 0x80: FRN 15 = I076 and nothing else
    items, sac_sic = cat021.items_of_block(block_of(bytes([0x01, 0x01, 0x80, 0xAA])))
    assert items == {"I076"} and sac_sic is None


def test_spare_frns_are_ignored_and_re_sp_are_named():
    # octet 6 holds FRN 36-42; octet 7 FRN 43-49: spare FRN 43 (0x80), RE is FRN 48 (0x04), SP FRN 49 (0x02)
    fspec = bytes([0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x86])
    items, _ = cat021.items_of_block(block_of(fspec))
    assert items == {"RE", "SP"}


def test_cut_short_fspec_raises():
    try:
        cat021.items_of_block(block_of(bytes([0x81])))
    except ValueError:
        return
    raise AssertionError("expected ValueError")


# ---------- values_of_block (BUG-005) ----------

VALUE_KEYS = ("icao24", "callsign", "lat", "lon", "geo_alt_ft", "baro_alt_ft", "squawk", "gs_kt", "track_deg",
              "vrate_fpm")
TOLERANCE = {"lat": 1e-6, "lon": 1e-6, "track_deg": 1e-4, "gs_kt": 1e-3}  # the decoder prints 7 decimals


def test_values_match_the_pipeline_point_for_every_fixture_record():
    points = pytest.importorskip("flightmind_pipeline.points")
    lines = [json.loads(line) for line in FIXTURE_JSONL.read_text(encoding="utf-8").splitlines() if line]
    assert len(lines) == 500
    seen = set()
    for n, entry in enumerate(lines, 1):
        values = cat021.values_of_block(block_of(bytes.fromhex(entry["hexdata"])))
        point = points.point_from_block(entry, "r1", n, 0, datetime(2026, 1, 1, tzinfo=timezone.utc))
        assert point is not None, n
        for key in VALUE_KEYS:
            expected = getattr(point, key)
            if expected is None:
                assert key not in values, (n, key, values.get(key))
                continue
            seen.add(key)
            if key in TOLERANCE:
                assert abs(values[key] - expected) <= TOLERANCE[key], (n, key, values[key], expected)
            else:
                assert values[key] == expected, (n, key, values[key], expected)
    assert seen == set(VALUE_KEYS)  # the fixture exercises every key


def test_empty_block_and_cut_short_fspec_give_nothing():
    assert cat021.values_of_block(b"") == {}
    assert cat021.values_of_block(bytes([21, 0, 3])) == {}
    assert cat021.values_of_block(block_of(bytes([0x81]))) == {}  # FX set, no second FSPEC octet


def test_record_cut_inside_i080_keeps_what_came_before():
    # FSPEC 0x85 0x10: I010, I130, then I080 (FRN 11). I130 is lat 45, lon -90; I080 has 2 of its 3 octets.
    lat, lon = (45 * 2 ** 23 // 180).to_bytes(3, "big"), (-90 * 2 ** 23 // 180).to_bytes(3, "big", signed=True)
    record = bytes([0x85, 0x10, 0x32, 0xC9]) + lat + lon + bytes([0x76, 0xCC])
    assert cat021.values_of_block(block_of(record)) == {"lat": 45.0, "lon": -90.0}
    assert cat021.values_of_block(block_of(record + bytes([0x67])))["icao24"] == "76cc67"
