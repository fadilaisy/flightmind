"""The synthetic sample recording the Load page offers (web/public/samples).

It must match its generator byte for byte, read like a real one-stream recording, and make the
detectors fire exactly once each, on the aircraft the script intends.

The regeneration and detector tests skip when aviconv-asterix is not installed, as in
test_cross_decoder.py, but fail when the CI environment variable is set. The structure test needs nothing extra.
"""

import importlib.util
import os
import re
import struct
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from flightmind_pipeline.detect_go_around import detect_go_around
from flightmind_pipeline.detect_holding import detect_holding
from flightmind_pipeline.detect_squawk import detect_squawk
from flightmind_pipeline.pcap_source import walk_pcap
from flightmind_pipeline.points import Point
from flightmind_pipeline.tracks import split_tracks


def _require_aviconv():
    """Import aviconv_asterix; skip locally if missing, fail when CI is set."""
    if os.environ.get("CI"):
        try:
            return importlib.import_module("aviconv_asterix")
        except ImportError:
            pytest.fail("aviconv_asterix is missing and CI is set; install the pipeline dev extras")
    return pytest.importorskip("aviconv_asterix")


ROOT = Path(__file__).resolve().parents[3]
SAMPLE = ROOT / "web" / "public" / "samples" / "flightmind-sample-cat021.pcap"
RECORDING = "flightmind-sample-cat021"
START = datetime(2026, 11, 15, 10, 0, 0, tzinfo=UTC)

# Intended aircraft: callsign and ICAO24 as written by scripts/make_sample_recording.py.
HOLDING = ("DEMO102", "f0d102")
GO_AROUND = ("DEMO103", "f0d103")
EMERGENCY = ("DEMO104", "f0d104")


def _packets(path: Path) -> list[tuple[int, bytes]]:
    """Return (byte offset of the pcap record, Ethernet frame) for each packet."""
    data = path.read_bytes()
    out, pos = [], 24
    while pos + 16 <= len(data):
        _, _, cap, _ = struct.unpack("<IIII", data[pos : pos + 16])
        out.append((pos, data[pos + 16 : pos + 16 + cap]))
        pos += 16 + cap
    assert pos == len(data), "trailing bytes after the last packet"
    return out


def _sum16(data: bytes) -> int:
    total = sum(struct.unpack(f">{len(data) // 2}H", data + b"\x00" * (len(data) % 2)))
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return total


def test_sample_is_a_small_one_stream_recording() -> None:
    assert SAMPLE.stat().st_size < 4_500_000
    walked = list(walk_pcap(SAMPLE))
    packets = _packets(SAMPLE)
    assert len(walked) == len(packets) > 5000
    assert [w[0] for w in walked] == list(range(1, len(packets) + 1))
    assert [w[1] for w in walked] == [offset for offset, _ in packets]

    times = [w[2] for w in walked]
    assert times == sorted(times)
    assert START <= times[0] < START + timedelta(seconds=2)
    assert 14 * 60 <= (times[-1] - times[0]).total_seconds() <= 16 * 60

    streams = set()
    for _, frame in packets:
        assert frame[12:14] == b"\x08\x00"  # IPv4
        ip = frame[14:]
        assert ip[0] == 0x45 and ip[9] == 17  # no options, UDP
        assert _sum16(ip[:20]) == 0xFFFF  # IP header checksum is valid
        sport, dport, length = struct.unpack(">HHH", ip[20:26])
        assert length == len(ip) - 20
        streams.add((ip[12:16], sport, ip[16:20], dport))
        block = ip[28:]
        assert block[0] == 21  # CAT021
        assert struct.unpack(">H", block[1:3])[0] == len(
            block
        )  # one block, nothing after it
    assert len(streams) == 1
    ((src, _, dst, _),) = streams
    assert src[0] == dst[0] == 10  # private addresses


def test_web_knows_the_size_of_the_committed_sample() -> None:
    """web/src/domain/sample.ts shows this size on the download link."""
    source = (ROOT / "web" / "src" / "domain" / "sample.ts").read_text(encoding="utf-8")
    match = re.search(r"SAMPLE_BYTES\s*=\s*([\d_]+)", source)
    assert match is not None
    assert int(match.group(1).replace("_", "")) == SAMPLE.stat().st_size
    assert f'SAMPLE_FILENAME = "{SAMPLE.name}"' in source


def test_regenerating_gives_the_committed_bytes() -> None:
    _require_aviconv()
    spec = importlib.util.spec_from_file_location(
        "make_sample_recording", ROOT / "scripts" / "make_sample_recording.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    assert module.build_pcap() == SAMPLE.read_bytes()


def _points() -> list[Point]:
    """Decode the sample with aviconv and build Points with the field meaning of points.py."""
    aviconv = _require_aviconv()
    points = []
    walked = {index: (offset, ts) for index, offset, ts in walk_pcap(SAMPLE)}
    for index, (_, frame) in enumerate(_packets(SAMPLE), start=1):
        (rec,) = list(aviconv.iter_records(frame[42:]))
        items = {key: bytes.fromhex(value) for key, value in rec.raw_items.items()}
        geo = int.from_bytes(items["I021/140"], "big", signed=True) * 6.25
        bvr = int.from_bytes(items["I021/155"], "big") & 0x7FFF
        bvr -= 0x8000 if bvr & 0x4000 else 0  # 15-bit two's complement
        offset, ts = walked[index]
        assert (rec.sac, rec.sic) == (0, 1)
        points.append(
            Point(
                ts=ts,
                record_index=index,
                raw_ref=f"{RECORDING}:{index}",
                raw_offset=offset,
                icao24=rec.icao_address.lower(),
                callsign=rec.callsign.strip() or None,
                lat=rec.lat,
                lon=rec.lon,
                geo_alt_ft=round(geo),
                baro_alt_ft=round(rec.flight_level * 100),
                gs_kt=rec.ground_speed_kt,
                track_deg=rec.track_angle_deg,
                vrate_fpm=round(bvr * 6.25),
                squawk=rec.mode3a,
                on_ground=bool(items["I021/040"][1] & 0x40),  # GBS, second octet
                nacp=(items["I021/090"][1] >> 1) & 0x0F,
                sac=rec.sac,
                sic=rec.sic,
            )
        )
    return points


def test_detectors_find_one_go_around_one_holding_and_one_7700() -> None:
    points = _points()
    assert {p.callsign for p in points if p.callsign} == {
        f"DEMO1{n:02d}" for n in range(1, 12)
    }

    events = []
    for track in split_tracks(points):
        for detect in (detect_go_around, detect_holding, detect_squawk):
            events.extend(detect(track))

    assert sorted(e.type for e in events) == ["go_around", "holding", "squawk_7700"]
    by_type = {e.type: e for e in events}

    holding = by_type["holding"]
    assert (holding.callsign, holding.icao24) == HOLDING
    assert holding.details["direction"] == "right"
    assert holding.details["circuits"] == 2
    assert holding.airport == "WIII"

    go_around = by_type["go_around"]
    assert (go_around.callsign, go_around.icao24) == GO_AROUND
    assert go_around.details["runway"] == "25L"
    assert (
        100 < go_around.details["min_hat_ft"] < 500
    )  # a low missed approach, not a wave-off at 2,000 ft

    squawk = by_type["squawk_7700"]
    assert (squawk.callsign, squawk.icao24) == EMERGENCY
    assert squawk.details["code"] == "7700"
    assert (squawk.end_ts - squawk.start_ts).total_seconds() == 299

    for event in events:  # every event cites records that exist in this recording
        assert event.raw_refs
        assert all(ref.startswith(f"{RECORDING}:") for ref in event.raw_refs)
