"""Write the synthetic sample recording that the web app offers on the Load page.

    .venv\\Scripts\\python.exe scripts/make_sample_recording.py   (Windows)
    python scripts/make_sample_recording.py                       (any platform, venv active)

The output is web/public/samples/flightmind-sample-cat021.pcap: about 15 minutes of made-up ADS-B
traffic near Jakarta Soekarno-Hatta (WIII), one CAT021 record per UDP packet, one stream.
Nothing is random, so every run writes the same bytes.

The traffic is scripted so that the pipeline's detectors fire exactly once each:
  DEMO102  holding pattern (two circuits on the extended centreline of 25L)
  DEMO103  go-around on 25L
  DEMO104  squawk 7700 for 5 minutes
and the rest are ordinary arrivals, departures and overflights.

Every number written to a record is quantised as in the real fixture
(fixtures/adsb_sample_500.pcap). aviconv_asterix builds the FSPEC and frames the record.
"""

from __future__ import annotations

import math
import struct
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "services" / "pipeline"))

import itertools

from aviconv_asterix import Cat021Record, encode_records
from aviconv_asterix.ia5 import encode_ia5
from flightmind_pipeline.geo import METRES_PER_DEG, RUNWAYS, Runway

OUTPUT = REPO / "web" / "public" / "samples" / "flightmind-sample-cat021.pcap"

START = datetime(2026, 11, 15, 10, 0, 0, tzinfo=UTC)
DURATION_S = 900
SAC, SIC = 0, 1

# One stream: private addresses, locally administered MACs.
ETH_DST = bytes.fromhex("020000000002")
ETH_SRC = bytes.fromhex("020000000001")
IP_SRC = bytes([10, 20, 30, 11])
IP_DST = bytes([10, 20, 30, 12])
PORT_SRC, PORT_DST = 42001, 8600

# Same file header as fixtures/adsb_sample_500.pcap.
PCAP_HEADER = bytes.fromhex("d4c3b2a10200040000000000000000000000040001000000")

KT_MS = 1852.0 / 3600.0  # knots to metres per second
FT_M = 0.3048
STD_MINUS_QNH_FT = (
    1013.25 - 1010
) * 27  # pressure altitude minus true altitude at QNH 1010
GEOID_FT = 85  # geometric height minus altitude above mean sea level, near WIII

I040_AIRBORNE = bytes.fromhex("0108")
I040_GROUND = bytes.fromhex("1148")


# ---------------------------------------------------------------------------------------------
# CAT021 encoding
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Report:
    """One aircraft report. A field left at None leaves its item out of the record."""

    icao: str  # six hex digits
    time_s: float  # seconds since midnight UTC, written to I073 and I075
    lat: float | None = None
    lon: float | None = None
    geo_height_ft: float | None = None
    flight_level: float | None = None  # units of 100 ft, steps of 0.25
    gs_kt: float | None = None
    track_deg: float | None = None
    bvr_fpm: float | None = None
    mode3a: str | None = None  # four octal digits
    callsign: str | None = None
    i040: bytes | None = I040_AIRBORNE
    quality: tuple[int, int, int, int] | None = (2, 7, 8, 11)  # NACv, NIC, NACp, PIC
    mops: int | None = 2
    status: int | None = 0  # I200 octet
    emitter: int | None = 5
    selected: tuple[int, int, float] | None = None  # I146: SAS, source, altitude in ft
    amplitude_dbm: int | None = None
    sac: int = SAC
    sic: int = SIC


def _s(value: int, octets: int) -> bytes:
    return value.to_bytes(octets, "big", signed=True)


def _u(value: int, octets: int) -> bytes:
    return value.to_bytes(octets, "big")


def encode_items(report: Report) -> dict[str, bytes]:
    """Return the octets of each item present in the report, keyed by item id."""
    items: dict[str, bytes] = {"I021/010": bytes([report.sac, report.sic])}
    if report.i040 is not None:
        items["I021/040"] = report.i040
    if report.lat is not None and report.lon is not None:
        scale = 2**23 / 180.0
        items["I021/130"] = _s(round(report.lat * scale), 3) + _s(
            round(report.lon * scale), 3
        )
    items["I021/080"] = bytes.fromhex(report.icao)
    time_raw = _u(round(report.time_s * 128) & 0xFFFFFF, 3)
    items["I021/073"] = time_raw
    items["I021/075"] = time_raw
    if report.geo_height_ft is not None:
        items["I021/140"] = _s(round(report.geo_height_ft / 6.25), 2)
    if report.quality is not None:
        nacv, nic, nacp, pic = report.quality
        items["I021/090"] = bytes(
            [
                (nacv & 7) << 5 | (nic & 15) << 1 | 1,
                2 << 5 | (nacp & 15) << 1 | 1,
                0x01,
                (pic & 15) << 4,
            ]
        )
    if report.mops is not None:
        items["I021/210"] = bytes([report.mops])
    if report.mode3a is not None:
        items["I021/070"] = _u(int(report.mode3a, 8) & 0o7777, 2)
    if report.flight_level is not None:
        items["I021/145"] = _s(round(report.flight_level * 4), 2)
    if report.status is not None:
        items["I021/200"] = bytes([report.status])
    if report.bvr_fpm is not None:
        items["I021/155"] = _u(round(report.bvr_fpm / 6.25) & 0x7FFF, 2)
    if report.gs_kt is not None and report.track_deg is not None:
        speed = round(report.gs_kt * 2**14 / 3600.0) & 0x7FFF
        angle = round(report.track_deg * 65536 / 360.0) & 0xFFFF
        items["I021/160"] = _u(speed, 2) + _u(angle, 2)
    if report.callsign is not None:
        items["I021/170"] = encode_ia5(report.callsign, length=6)
    if report.emitter is not None:
        items["I021/020"] = bytes([report.emitter])
    if report.selected is not None:
        sas, source, alt_ft = report.selected
        items["I021/146"] = _u(
            (sas & 1) << 15 | (source & 3) << 13 | (round(alt_ft / 25) & 0x1FFF), 2
        )
    if report.amplitude_dbm is not None:
        items["I021/132"] = _s(report.amplitude_dbm, 1)
    return items


def encode_report(report: Report) -> bytes:
    """Return one ASTERIX data block (category, length, one CAT021 record) for the report."""
    items = {key: value.hex() for key, value in encode_items(report).items()}
    return encode_records(
        [Cat021Record(sac=report.sac, sic=report.sic, raw_items=items)]
    )


# ---------------------------------------------------------------------------------------------
# Packets and pcap
# ---------------------------------------------------------------------------------------------


def _checksum(data: bytes) -> int:
    if len(data) % 2:
        data += b"\x00"
    total = sum(struct.unpack(f">{len(data) // 2}H", data))
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return ~total & 0xFFFF


def udp_packet(payload: bytes, ident: int) -> bytes:
    """Return an Ethernet frame carrying payload in one IPv4/UDP datagram."""
    udp_len = 8 + len(payload)
    udp = struct.pack(">HHHH", PORT_SRC, PORT_DST, udp_len, 0) + payload
    pseudo = IP_SRC + IP_DST + struct.pack(">BBH", 0, 17, udp_len)
    udp_sum = _checksum(pseudo + udp) or 0xFFFF
    udp = udp[:6] + struct.pack(">H", udp_sum) + udp[8:]
    ip = struct.pack(
        ">BBHHHBBH", 0x45, 0, 20 + udp_len, ident & 0xFFFF, 0x4000, 64, 17, 0
    )
    ip += IP_SRC + IP_DST
    ip = ip[:10] + struct.pack(">H", _checksum(ip)) + ip[12:]
    return ETH_DST + ETH_SRC + b"\x08\x00" + ip + udp


def pcap_record(ts_sec: int, ts_usec: int, packet: bytes) -> bytes:
    return struct.pack("<IIII", ts_sec, ts_usec, len(packet), len(packet)) + packet


# ---------------------------------------------------------------------------------------------
# Flight scripts
# ---------------------------------------------------------------------------------------------


@dataclass
class State:
    """Aircraft state in a runway frame: along (m, positive in landing direction), cross (m)."""

    t: int
    along: float
    cross: float
    hdg: float
    gs_kt: float
    alt_ft: float  # above mean sea level
    vrate_fpm: float
    ground: bool = False


@dataclass
class Flight:
    callsign: str
    icao: str
    runway: Runway
    squawk: str
    rows: list[State]
    emitter: int = 5
    selected_ft: float = 0.0
    emergency: tuple[int, int, str] | None = None  # from t, until t, code
    note: str = ""
    index: int = field(default=0)


RWY = {r.name: r for r in RUNWAYS}
TAN3 = math.tan(math.radians(3.0))
GLIDE_FT_PER_M = TAN3 / FT_M
DESCENT_FT_PER_M = 0.22
INTERCEPT_M = 16000.0
TOUCHDOWN_M = 300.0


def advance(
    s: State, gs_kt: float, turn_dps: float, bearing: float
) -> tuple[float, float, float]:
    """Return (along, cross, hdg) one second later: exact arc for a constant turn rate."""
    half = math.radians(turn_dps) / 2
    dist = gs_kt * KT_MS * (math.sin(half) / half if half else 1.0)
    mid = math.radians(s.hdg + turn_dps / 2 - bearing)
    return (
        s.along + dist * math.cos(mid),
        s.cross + dist * math.sin(mid),
        (s.hdg + turn_dps) % 360,
    )


def _glide_alt(along: float, elev: float) -> float:
    if along >= 0:
        return elev + 50.0 * max(0.0, 1 - along / TOUCHDOWN_M)
    return elev + 50.0 + -along * GLIDE_FT_PER_M


def _arrival_alt(along: float, level: float, elev: float) -> float:
    """Level, then a straight descent, then the 3 degree glide path."""
    glide = _glide_alt(along, elev)
    if along >= -INTERCEPT_M:
        return glide
    at_intercept = _glide_alt(-INTERCEPT_M, elev)
    start = -INTERCEPT_M - (level - at_intercept) / DESCENT_FT_PER_M
    if along <= start:
        return level
    return level - (along - start) * DESCENT_FT_PER_M


def _arrival_gs(along: float, along0: float, gs0: float) -> float:
    points = [(along0, gs0)] + [
        p
        for p in ((-25000.0, 210.0), (-12000.0, 170.0), (-5000.0, 145.0), (0.0, 135.0))
        if p[0] > along0
    ]
    if along <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in itertools.pairwise(points):
        if along <= x1:
            return y0 + (y1 - y0) * (along - x0) / (x1 - x0)
    return points[-1][1]


def arrival(
    rwy: Runway,
    t0: int,
    level_ft: float,
    along0: float,
    gs0: float,
    *,
    go_around_at: float | None = None,
) -> list[State]:
    """Fly the extended centreline to touchdown and roll-out, or climb away at go_around_at."""
    rows: list[State] = []
    along, t = along0, t0
    mode, k, ga_gs = "approach", 0, 0.0
    ga_vr = (-200.0, 1200.0, 2200.0)
    while t < DURATION_S:
        if mode == "approach" and go_around_at is not None and along >= go_around_at:
            mode = "ga"
            ga_gs = _arrival_gs(along, along0, gs0)
        if mode == "ga":
            alt = (
                _arrival_alt(along, level_ft, rwy.elev_ft)
                if k == 0
                else rows[-1].alt_ft + rows[-1].vrate_fpm / 60
            )
            vr = ga_vr[k] if k < 3 else min(2200.0, max(0.0, (3000.0 - alt) * 60))
            gs = min(165.0, ga_gs + k)
            k += 1
        elif mode == "roll" or along >= TOUCHDOWN_M:
            mode = "roll"
            gs = (
                rows[-1].gs_kt if rows[-1].ground else _arrival_gs(along, along0, gs0)
            ) - 3.9
            if gs < 30:
                break
            alt, vr = rwy.elev_ft, 0.0
        else:
            gs = _arrival_gs(along, along0, gs0)
            alt = _arrival_alt(along, level_ft, rwy.elev_ft)
            nxt = along + gs * KT_MS
            vr = (_arrival_alt(nxt, level_ft, rwy.elev_ft) - alt) * 60
        row = State(t, along, 0.0, rwy.bearing_deg, gs, alt, vr, ground=mode == "roll")
        rows.append(row)
        along, _, _ = advance(row, gs, 0.0, rwy.bearing_deg)
        t += 1
    return rows


def hold(
    rwy: Runway, t0: int, along0: float, alt_ft: float, gs_kt: float = 220.0
) -> tuple[list[State], State]:
    """Fly inbound for 90 s, then four half-turns of a right-hand racetrack.

    Turns are 3 deg/s for 60 s and legs are 60 s. Returns the rows and the state one second after
    the last row, on the inbound heading, for the descent that follows.
    """
    plan = [
        ("S", 90),
        ("R", 60),
        ("S", 60),
        ("R", 60),
        ("S", 60),
        ("R", 60),
        ("S", 60),
        ("R", 60),
    ]
    rows: list[State] = []
    s = State(t0, along0, 0.0, rwy.bearing_deg, gs_kt, alt_ft, 0.0)
    for leg, seconds in plan:
        for _ in range(seconds):
            rows.append(s)
            along, cross, hdg = advance(
                s, gs_kt, 3.0 if leg == "R" else 0.0, rwy.bearing_deg
            )
            s = State(s.t + 1, along, cross, hdg, gs_kt, alt_ft, 0.0)
    return rows, s


def departure(
    rwy: Runway, t0: int, level_ft: float, *, turn_dps: float = 0.0
) -> list[State]:
    """Line up for 10 s, roll, lift off at 145 kt, climb to level_ft, optionally turn 90 degrees."""
    rows: list[State] = []
    t, along, cross, hdg = t0, 0.0, 0.0, rwy.bearing_deg
    gs, alt, ground, k, turned = 0.0, float(rwy.elev_ft), True, 0, 0.0
    while t < DURATION_S:
        if ground and t - t0 >= 10:
            gs += 3.5
        if ground and gs >= 145:
            ground = False
        vr = 0.0
        if not ground:
            vr = (800.0, 1800.0)[k] if k < 2 else 2600.0
            vr = min(vr, max(0.0, (level_ft - alt) * 60))
            k += 1
            gs = min(240.0, gs + 0.8)
        turn = 0.0
        if turn_dps and not ground and alt >= 2500 and abs(turned) < 90:
            turn = turn_dps
            turned += turn
        row = State(t, along, cross, hdg, gs, alt, vr, ground)
        rows.append(row)
        along, cross, hdg = advance(row, gs, turn, rwy.bearing_deg)
        alt += vr / 60
        t += 1
    return rows


def overflight(
    rwy: Runway,
    t0: int,
    t1: int,
    east_m: float,
    north_m: float,
    hdg: float,
    gs_kt: float,
    alt_ft: float,
) -> list[State]:
    """Fly a straight line at constant altitude from a point given east and north of the threshold."""
    b = math.radians(rwy.bearing_deg)
    s = State(
        t0,
        east_m * math.sin(b) + north_m * math.cos(b),
        east_m * math.cos(b) - north_m * math.sin(b),
        hdg,
        gs_kt,
        alt_ft,
        0.0,
    )
    rows: list[State] = []
    while s.t < t1:
        rows.append(s)
        along, cross, h = advance(s, gs_kt, 0.0, rwy.bearing_deg)
        s = State(s.t + 1, along, cross, h, gs_kt, alt_ft, 0.0)
    return rows


def build_flights() -> list[Flight]:
    r25l, r25r = RWY["25L"], RWY["25R"]
    flights: list[Flight] = []

    def add(callsign: str, rwy: Runway, rows: list[State], squawk: str, **kw) -> None:
        flights.append(
            Flight(callsign, f"F0D1{len(flights) + 1:02X}", rwy, squawk, rows, **kw)
        )

    add(
        "DEMO101",
        r25l,
        arrival(r25l, 0, 4000, -52000.0, 220.0),
        "2101",
        selected_ft=3000,
        note="arrival 25L",
    )

    # Holding: 90 s inbound to the fix, two circuits of the racetrack, then descent to 25L.
    fix_along = -38000.0
    hold_rows, out = hold(r25l, 0, fix_along - 90 * 220 * KT_MS, 7000.0)
    resume = arrival(r25l, out.t, 7000, out.along, 220.0)
    add("DEMO102", r25l, hold_rows + resume, "2102", selected_ft=7000, note="holding")

    add(
        "DEMO103",
        r25l,
        arrival(r25l, 250, 3500, -40000.0, 200.0, go_around_at=-1300.0),
        "2103",
        selected_ft=3000,
        note="go-around 25L",
    )
    add(
        "DEMO104",
        r25r,
        arrival(r25r, 0, 8000, -52000.0, 230.0),
        "4417",
        emitter=3,
        selected_ft=8000,
        emergency=(200, 500, "7700"),
        note="squawk 7700",
    )
    add(
        "DEMO105",
        r25r,
        departure(r25r, 100, 9000),
        "2105",
        selected_ft=9000,
        note="departure 25R",
    )
    add(
        "DEMO106",
        r25l,
        departure(r25l, 560, 7000),
        "2106",
        selected_ft=7000,
        note="departure 25L",
    )
    add(
        "DEMO107",
        r25r,
        arrival(r25r, 60, 3500, -38000.0, 200.0),
        "2107",
        selected_ft=3000,
        note="arrival 25R",
    )
    add(
        "DEMO108",
        r25l,
        overflight(r25l, 100, 700, -65000.0, 35000.0, 100.0, 420.0, 35000.0),
        "2110",
        emitter=5,
        selected_ft=35000,
        note="overflight",
    )
    add(
        "DEMO109",
        r25r,
        arrival(r25r, 380, 4000, -50000.0, 220.0),
        "2111",
        selected_ft=3000,
        note="arrival 25R",
    )
    add(
        "DEMO110",
        r25r,
        departure(r25r, 300, 6000, turn_dps=-3.0),
        "2112",
        selected_ft=6000,
        note="departure 25R, left turn",
    )
    add(
        "DEMO111",
        r25l,
        overflight(r25l, 200, 800, 60000.0, -30000.0, 285.0, 380.0, 29000.0),
        "2113",
        emitter=3,
        selected_ft=29000,
        note="overflight",
    )
    return flights


def to_report(f: Flight, s: State, ts: float) -> Report:
    rwy = f.runway
    b = math.radians(rwy.bearing_deg)
    east = s.along * math.sin(b) + s.cross * math.cos(b)
    north = s.along * math.cos(b) - s.cross * math.sin(b)
    lat = rwy.lat + north / METRES_PER_DEG
    lon = rwy.lon + east / (METRES_PER_DEG * math.cos(math.radians(rwy.lat)))
    code = f.squawk
    if f.emergency is not None and f.emergency[0] <= s.t < f.emergency[1]:
        code = f.emergency[2]
    tod = ts - START.timestamp()
    return Report(
        icao=f.icao,
        time_s=36000.0 + tod,
        lat=lat,
        lon=lon,
        geo_height_ft=s.alt_ft + GEOID_FT,
        flight_level=round((s.alt_ft + STD_MINUS_QNH_FT) / 25) / 4,
        gs_kt=s.gs_kt,
        track_deg=s.hdg,
        bvr_fpm=s.vrate_fpm,
        mode3a=code,
        callsign=f.callsign,
        i040=I040_GROUND if s.ground else I040_AIRBORNE,
        emitter=f.emitter,
        selected=(1, 2, f.selected_ft),
        amplitude_dbm=-(72 + (f.index * 5 + s.t) % 12),
    )


def build_pcap() -> bytes:
    flights = build_flights()
    for i, f in enumerate(flights):
        f.index = i
    events: list[tuple[float, int, Flight, State]] = []
    for f in flights:
        offset = (
            f.index * 0.0731
        )  # each aircraft reports at its own fraction of the second
        for s in f.rows:
            events.append((START.timestamp() + s.t + offset, f.index, f, s))
    events.sort(key=lambda e: (e[0], e[1]))
    out = bytearray(PCAP_HEADER)
    for n, (ts, _, f, s) in enumerate(events):
        sec = math.floor(ts)
        usec = round((ts - sec) * 1_000_000)
        out += pcap_record(sec, usec, udp_packet(encode_report(to_report(f, s, ts)), n))
    return bytes(out)


def main() -> None:
    data = build_pcap()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_bytes(data)
    flights = build_flights()
    print(
        f"wrote {OUTPUT} ({len(data)} bytes, {sum(len(f.rows) for f in flights)} packets)"
    )
    for f in flights:
        print(f"  {f.callsign} {f.icao} {len(f.rows):4d} records  {f.note}")


if __name__ == "__main__":
    main()
