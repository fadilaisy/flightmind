"""A small CAT021 FSPEC reader (SCRUM-68). Pure Python, no dependencies.

The server has no ASTERIX decoder at scan time, but which data items a record carries is
written in its FSPEC (field specification) alone. `items_of_block` reads the FSPEC of the first
record of one block (one record per block, as the pipeline assumes) and returns the item names
such as "I130". The UAP (the FRN to item table) is CAT021 edition 2.x and is checked against the
reference decoder's output in fixtures/adsb_sample_500.decoded.jsonl by tests/test_cat021.py.
The table differs from the first draft at FRN 34-42: I110 is FRN 34, then I016, I008, I271,
I132, I250, I260, I400, I295 (the fixture has I132 where the draft put I250).
"""
from typing import Optional, Set, Tuple

# FRN 1.. in order; None is a spare FRN. FRN 48 is the Reserved Expansion field, FRN 49 the
# Special Purpose field.
UAP = (
    "I010", "I040", "I161", "I015", "I071", "I130", "I131",
    "I072", "I150", "I151", "I080", "I073", "I074", "I075",
    "I076", "I140", "I090", "I210", "I070", "I230", "I145",
    "I152", "I200", "I155", "I157", "I160", "I165", "I077",
    "I170", "I020", "I220", "I146", "I148", "I110", "I016",
    "I008", "I271", "I132", "I250", "I260", "I400", "I295",
    None, None, None, None, None, "RE", "SP",
)

HEADER_LEN = 3  # CAT (1 byte) + LEN (2 bytes)


def fspec_items(data: bytes, pos: int = 0) -> Tuple[Set[str], int]:
    """(items present, offset of the first byte after the FSPEC) for the record starting at pos.

    Raises ValueError when the FSPEC runs past the end of data.
    """
    items: Set[str] = set()
    frn = 0
    while True:
        if pos >= len(data):
            raise ValueError("The FSPEC is cut short.")
        octet = data[pos]
        pos += 1
        for bit in range(7):  # MSB first; the lowest bit is FX
            frn += 1
            if octet & (0x80 >> bit) and frn <= len(UAP) and UAP[frn - 1]:
                items.add(UAP[frn - 1])
        if not octet & 0x01:
            return items, pos


def items_of_block(block: bytes) -> Tuple[Set[str], Optional[Tuple[int, int]]]:
    """(items of the first record, (SAC, SIC) when I010 is present) for one ASTERIX data block.

    Raises ValueError when the block is too short to hold an FSPEC.
    """
    if len(block) <= HEADER_LEN:
        raise ValueError("The block has no record.")
    items, after = fspec_items(block, HEADER_LEN)
    sac_sic = None
    if "I010" in items and after + 2 <= len(block):
        sac_sic = (block[after], block[after + 1])  # I010 is FRN 1, so it is the first item after the FSPEC
    return items, sac_sic


# ---------- values for the Preview step (BUG-005) ----------
#
# Before an upload is processed there is no stored telemetry, so the preview reads the values
# itself. Every item it shows is at FRN 29 or lower, and up to there each item has a fixed length
# or is an FX-extended one (I040, I090), so no compound item has to be parsed. The keys and units
# are the ones the pipeline stores (points.point_from_block), so a record looks the same before
# and after processing. tests/test_cat021.py checks them against the reference decoder.

_FIXED_LEN = {
    "I010": 2, "I161": 2, "I015": 1, "I071": 3, "I130": 6, "I131": 8, "I072": 3, "I150": 2,
    "I151": 2, "I080": 3, "I073": 3, "I074": 4, "I075": 3, "I076": 4, "I140": 2, "I210": 1,
    "I070": 2, "I230": 2, "I145": 2, "I152": 2, "I200": 1, "I155": 2, "I157": 2, "I160": 4,
    "I165": 1, "I077": 3, "I170": 6,
}
_FX_EXTENDED = {"I040", "I090"}
_LAST_FRN = 29  # I170, the last item the preview needs
_GEO_ALT_SENTINEL_FT = 150000  # as in the pipeline: a larger I140 value means "no height"
_IA5 = " ABCDEFGHIJKLMNOPQRSTUVWXYZ                     0123456789      "


def _signed(value: int, bits: int) -> int:
    return value - (1 << bits) if value & (1 << (bits - 1)) else value


def _callsign(raw: bytes) -> str:
    n = int.from_bytes(raw, "big")
    return "".join(_IA5[(n >> shift) & 0x3F] for shift in range(42, -1, -6))


def preview_values(block: bytes) -> dict:
    """Decoded values of the first record of one block, as the pipeline would store them.

    Returns only what the record carries, under the telemetry column names (icao24, callsign, lat,
    lon, geo_alt_ft, baro_alt_ft, squawk, gs_kt, track_deg, vrate_fpm). A record cut short gives
    the values read before the cut.
    """
    if len(block) <= HEADER_LEN:
        return {}
    try:
        present, pos = fspec_items(block, HEADER_LEN)
    except ValueError:
        return {}
    raw: dict = {}
    for frn, item in enumerate(UAP[:_LAST_FRN], start=1):
        if item not in present:
            continue
        if item in _FX_EXTENDED:
            while pos < len(block) and block[pos] & 0x01:
                pos += 1
            pos += 1
            continue
        end = pos + _FIXED_LEN[item]
        if end > len(block):
            break
        raw[item] = block[pos:end]
        pos = end

    out: dict = {}
    if "I080" in raw:
        out["icao24"] = raw["I080"].hex()
    if "I170" in raw:
        callsign = _callsign(raw["I170"]).strip()
        if callsign:
            out["callsign"] = callsign
    if "I130" in raw:
        b = raw["I130"]
        out["lat"] = _signed(int.from_bytes(b[0:3], "big"), 24) * 180 / 2**23
        out["lon"] = _signed(int.from_bytes(b[3:6], "big"), 24) * 180 / 2**23
    if "I140" in raw:
        height = _signed(int.from_bytes(raw["I140"], "big"), 16) * 6.25
        if height < _GEO_ALT_SENTINEL_FT:
            out["geo_alt_ft"] = round(height)
    if "I145" in raw:
        out["baro_alt_ft"] = round(_signed(int.from_bytes(raw["I145"], "big"), 16) / 4 * 100)
    if "I070" in raw:
        out["squawk"] = format(int.from_bytes(raw["I070"], "big") & 0x0FFF, "04o")
    if "I160" in raw:
        b = raw["I160"]
        out["gs_kt"] = (int.from_bytes(b[0:2], "big") & 0x7FFF) * 2**-14 * 3600.0
        out["track_deg"] = int.from_bytes(b[2:4], "big") * 360 / 2**16
    for item in ("I155", "I157"):  # barometric vertical rate first, as the pipeline does
        if item in raw:
            out["vrate_fpm"] = round(_signed(int.from_bytes(raw[item], "big") & 0x7FFF, 15) * 6.25)
            break
    return out
