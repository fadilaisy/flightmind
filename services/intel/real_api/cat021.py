"""A small CAT021 FSPEC reader (SCRUM-68). Pure Python, no dependencies.

The server has no ASTERIX decoder at scan time, but which data items a record carries is
written in its FSPEC (field specification) alone. `items_of_block` reads the FSPEC of the first
record of one block (one record per block, as the pipeline assumes) and returns the item names
such as "I130". The UAP (the FRN to item table) is CAT021 edition 2.x and is checked against the
reference decoder's output in fixtures/adsb_sample_500.decoded.jsonl by tests/test_cat021.py.
The table differs from the first draft at FRN 34-42: I110 is FRN 34, then I016, I008, I271,
I132, I250, I260, I400, I295 (the fixture has I132 where the draft put I250).

`values_of_block` (BUG-005) also reads the values the Preview step shows before an upload is
processed, with the keys, units and rounding of the pipeline's points.point_from_block, so the
values match the telemetry rows stored later.
"""
from typing import Dict, Optional, Set, Tuple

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


# ---------- values (BUG-005) ----------

# Octets of every item up to FRN 29 (I170), the last item read. None marks the two FX-extended
# items, I040 and I090: one octet each until the FX bit (the lowest) is 0. No compound item comes
# before FRN 29, so the walk never needs one.
ITEM_LENGTHS = {
    "I010": 2, "I040": None, "I161": 2, "I015": 1, "I071": 3, "I130": 6, "I131": 8,
    "I072": 3, "I150": 2, "I151": 2, "I080": 3, "I073": 3, "I074": 4, "I075": 3,
    "I076": 4, "I140": 2, "I090": None, "I210": 1, "I070": 2, "I230": 2, "I145": 2,
    "I152": 2, "I200": 1, "I155": 2, "I157": 2, "I160": 4, "I165": 2, "I077": 3,
    "I170": 6,
}
LAST_FRN_READ = 29

# Same as points.GEO_ALT_SENTINEL_FT: 150000 ft or more means "greater than", not a value.
GEO_ALT_SENTINEL_FT = 150000


def _signed15(word: int) -> int:
    """The low 15 bits of a 16-bit word as two's complement (the top bit is RE)."""
    value = word & 0x7FFF
    return value - 0x8000 if value & 0x4000 else value


def _ia5(data: bytes) -> str:
    """8 characters of 6-bit IA-5: values below 32 are letters (1 = A), the rest are ASCII as is."""
    bits = int.from_bytes(data, "big")
    chars = ((bits >> (42 - 6 * i)) & 0x3F for i in range(8))
    return "".join(chr(c if c & 0x20 else c | 0x40) for c in chars)


def _read_item(name: str, data: bytes, out: Dict[str, object]) -> None:
    """Put the values of one item into out, as point_from_block would store them."""
    if name == "I080":
        out["icao24"] = data.hex()
    elif name == "I130":
        out["lat"] = int.from_bytes(data[:3], "big", signed=True) * 180 / 2 ** 23
        out["lon"] = int.from_bytes(data[3:], "big", signed=True) * 180 / 2 ** 23
    elif name == "I140":
        height = int.from_bytes(data, "big", signed=True) * 6.25
        if height < GEO_ALT_SENTINEL_FT:
            out["geo_alt_ft"] = round(height)
    elif name == "I070":
        out["squawk"] = f"{int.from_bytes(data, 'big') & 0x0FFF:04o}"
    elif name == "I145":
        out["baro_alt_ft"] = round(int.from_bytes(data, "big", signed=True) * 0.25 * 100)
    elif name in ("I155", "I157"):  # I155 (barometric) wins; it comes first in FRN order
        out.setdefault("vrate_fpm", round(_signed15(int.from_bytes(data, "big")) * 6.25))
    elif name == "I160":
        out["gs_kt"] = (int.from_bytes(data[:2], "big") & 0x7FFF) / 2 ** 14 * 3600.0
        out["track_deg"] = int.from_bytes(data[2:], "big") * 360 / 2 ** 16
    elif name == "I170":
        callsign = _ia5(data).strip()
        if callsign:
            out["callsign"] = callsign


def values_of_block(block: bytes) -> Dict[str, object]:
    """Decoded values of the first record of one ASTERIX data block, each key only when present.

    Keys: icao24, callsign, lat, lon, geo_alt_ft, baro_alt_ft, squawk, gs_kt, track_deg,
    vrate_fpm. A record cut short gives the values read before the cut; a block with no
    readable FSPEC gives {}. Never raises, since it runs on whatever bytes an upload holds.
    """
    if len(block) <= HEADER_LEN:
        return {}
    try:
        items, pos = fspec_items(block, HEADER_LEN)
    except ValueError:
        return {}
    out: Dict[str, object] = {}
    for name in UAP[:LAST_FRN_READ]:
        if name not in items:
            continue
        size = ITEM_LENGTHS[name]
        if size is None:
            end = pos
            while True:
                if end >= len(block):
                    return out
                end += 1
                if not block[end - 1] & 0x01:
                    break
        else:
            end = pos + size
            if end > len(block):
                return out
        _read_item(name, block[pos:end], out)
        pos = end
    return out
