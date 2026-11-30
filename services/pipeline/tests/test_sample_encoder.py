"""The sample generator's CAT021 encoder must write the same bytes as a real recording.

The values come from the Croatia Control decoder's JSON for the real fixture
(fixtures/adsb_sample_500.decoded.jsonl), not from the bytes we compare against. Each decoded
record is rebuilt as a Report, encoded with the generator's own encode_report, and compared with
the UDP payload of the same packet in fixtures/adsb_sample_500.pcap.

Skipped when aviconv-asterix is not installed (the generator needs it).
"""

import importlib.util
import json
import struct
import sys
from pathlib import Path

import pytest

pytest.importorskip("aviconv_asterix")

ROOT = Path(__file__).resolve().parents[3]
PCAP = ROOT / "fixtures" / "adsb_sample_500.pcap"
JSONL = ROOT / "fixtures" / "adsb_sample_500.decoded.jsonl"

# Items the generator can write. A real record with any other item is not comparable.
SUPPORTED = {
    "I010", "I040", "I130", "I080", "I073", "I075", "I140", "I090", "I210", "I070",
    "I145", "I200", "I155", "I160", "I170", "I020", "I146", "I132",
}  # fmt: skip


def _load_generator():
    path = ROOT / "scripts" / "make_sample_recording.py"
    spec = importlib.util.spec_from_file_location("make_sample_recording", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


gen = _load_generator()


def _payloads(path: Path) -> list[bytes]:
    data = path.read_bytes()
    out, pos = [], 24
    while pos + 16 <= len(data):
        _, _, cap, _ = struct.unpack("<IIII", data[pos : pos + 16])
        pos += 16
        out.append(data[pos + 42 : pos + cap])
        pos += cap
    return out


def _report(cat: dict):
    """Rebuild a Report from the decoder's JSON, or None when the record is outside the encoder's scope."""
    if not set(cat) <= SUPPORTED:
        return None
    i040, i090, i200 = cat["I040"], cat.get("I090", {}), cat.get("I200", {})
    airborne = {
        "ATP": 0,
        "ARC": 0,
        "RC": 0,
        "RAB": 0,
        "FX": 0,
        "DCR": 0,
        "GBS": 0,
        "SIM": 0,
        "TST": 0,
        "SAA": 1,
        "CL": 0,
    }
    ground = {**airborne, "ARC": 2, "GBS": 1}
    if i040 not in (airborne, ground):
        return None
    if cat["I073"]["time_reception_position"] != cat["I075"]["time_reception_velocity"]:
        return None
    if (
        "PIC" not in i090
        or any(i090[k] for k in ("NICbaro", "SILS", "SDA", "GVA"))
        or i090["SIL"] != 2
    ):
        return None
    if any(i200.values()) or cat.get("I210") != {
        "spare": 0,
        "VNS": 0,
        "VN": 0,
        "LTT": 2,
    }:
        return None
    if cat.get("I155", {}).get("RE") or "I160" not in cat or "I080" not in cat:
        return None
    i146 = cat.get("I146")
    return gen.Report(
        sac=cat["I010"]["SAC"],
        sic=cat["I010"]["SIC"],
        icao=cat["I080"]["TAddr"],
        time_s=cat["I073"]["time_reception_position"],
        lat=cat["I130"]["Lat"] if "I130" in cat else None,
        lon=cat["I130"]["Lon"] if "I130" in cat else None,
        geo_height_ft=cat["I140"]["geometric_height"] if "I140" in cat else None,
        flight_level=cat["I145"]["FL"] if "I145" in cat else None,
        gs_kt=cat["I160"]["GS"] * 3600.0,
        track_deg=cat["I160"]["TA"],
        bvr_fpm=cat["I155"]["BVR"] if "I155" in cat else None,
        mode3a=cat["I070"]["Mode3A"] if "I070" in cat else None,
        callsign=cat["I170"]["TId"] if "I170" in cat else None,
        i040=gen.I040_GROUND if i040["GBS"] else gen.I040_AIRBORNE,
        quality=(i090["NUCr_or_NACv"], i090["NUCp_or_NIC"], i090["NACp"], i090["PIC"]),
        status=0 if "I200" in cat else None,
        emitter=cat["I020"]["ECAT"] if "I020" in cat else None,
        selected=(i146["SAS"], i146["Source"], i146["Alt"]) if i146 else None,
        amplitude_dbm=int(cat["I132"]["MAM"]) if "I132" in cat else None,
    )


def test_encoder_reproduces_real_record_bytes() -> None:
    payloads = _payloads(PCAP)
    blocks = [
        json.loads(line)
        for line in JSONL.read_text(encoding="utf-8").splitlines()
        if line
    ]
    assert len(payloads) == len(blocks) == 500

    compared = 0
    grounded = 0
    callsigns = 0
    for n, (payload, block) in enumerate(zip(payloads, blocks), start=1):
        report = _report(block["CAT021"])
        if report is None:
            continue
        assert gen.encode_report(report) == payload, f"packet {n}"
        compared += 1
        grounded += report.i040 == gen.I040_GROUND
        callsigns += report.callsign is not None
    # Guard against a vacuous pass: many records, both ground and airborne, with callsigns.
    assert compared >= 100
    assert grounded >= 5
    assert callsigns >= 50
