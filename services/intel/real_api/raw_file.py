"""Read one recorded ASTERIX block back from its recording file (SCRUM-37).

A raw_ref is '<recording_id>:<record_index>', with record_index 1-based. The pipeline stores
raw_offset, the byte offset of the record in its file, for every telemetry row it keeps:

- classic pcap: the start of the 16-byte packet record header
- pcapng: the start of the Enhanced (or Simple) Packet Block
- raw ASTERIX (.atx/.ast/.bin): the start of the block (1-byte CAT, 2-byte LEN)

Records the pipeline did not keep have no row, so their offset is found by walking the file
from the start, reading headers only. The packet's link, IP and UDP headers are removed, so
what comes back is the ASTERIX block as it was sent.
"""
import os
import struct
from datetime import datetime, timedelta, timezone
from typing import BinaryIO, Iterator, List, Optional, Sequence, Tuple

PCAP_MAGICS = {
    b"\xd4\xc3\xb2\xa1": "<",  # little-endian, microseconds
    b"\x4d\x3c\xb2\xa1": "<",  # little-endian, nanoseconds
    b"\xa1\xb2\xc3\xd4": ">",
    b"\xa1\xb2\x3c\x4d": ">",
}
PCAP_NANO_MAGICS = (b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d")
PCAPNG_SHB = b"\x0a\x0d\x0d\x0a"
PCAPNG_IDB, PCAPNG_EPB, PCAPNG_SPB = 1, 6, 3

LINK_ETHERNET, LINK_RAW, LINK_RAW_IP, LINK_LINUX_SLL = 1, 101, 228, 113


class RawFileError(Exception):
    """The file is missing or not in a format this reader knows. The message is safe to show."""


def _format(f: BinaryIO) -> Tuple[str, str, int]:
    """(kind, byte order, link type) from the first bytes. kind is pcap, pcapng or raw."""
    head = f.read(24)
    if head[:4] in PCAP_MAGICS:
        if len(head) < 24:
            raise RawFileError("The pcap file header is cut short.")
        order = PCAP_MAGICS[head[:4]]
        return "pcap", order, struct.unpack(order + "I", head[20:24])[0] & 0xFFFF  # upper bits are FCS flags
    if head[:4] == PCAPNG_SHB:
        order = "<" if head[8:12] == b"\x4d\x3c\x2b\x1a" else ">"
        try:
            return "pcapng", order, _pcapng_link_type(f, order)
        except struct.error:
            raise RawFileError("The pcapng file has a broken block.") from None
    if head[:1] and len(head) >= 3:
        return "raw", ">", 0
    raise RawFileError("The recording file is empty.")


def _pcapng_link_type(f: BinaryIO, order: str) -> int:
    """Link type of the first Interface Description Block (one interface is assumed)."""
    f.seek(0)
    for block_type, offset, length in _pcapng_blocks(f, order):
        if block_type == PCAPNG_IDB:
            f.seek(offset + 8)
            return struct.unpack(order + "H", f.read(2))[0]
    return LINK_ETHERNET


def _pcapng_blocks(f: BinaryIO, order: str) -> Iterator[Tuple[int, int, int]]:
    offset = 0
    while True:
        f.seek(offset)
        head = f.read(8)
        if len(head) < 8:
            return
        block_type, length = struct.unpack(order + "II", head)
        if length < 12:
            raise RawFileError("The pcapng file has a broken block.")
        yield block_type, offset, length
        offset += length


def iter_offsets(f: BinaryIO, kind: str, order: str) -> Iterator[Tuple[int, int]]:
    """(record_index, offset) for every packet or block, record_index from 1."""
    index = 0
    if kind == "pcap":
        offset = 24
        while True:
            f.seek(offset)
            rec = f.read(16)
            if len(rec) < 16:
                return
            index += 1
            yield index, offset
            offset += 16 + struct.unpack(order + "I", rec[8:12])[0]
    elif kind == "pcapng":
        for block_type, offset, _ in _pcapng_blocks(f, order):
            if block_type in (PCAPNG_EPB, PCAPNG_SPB):
                index += 1
                yield index, offset
    else:
        offset = 0
        while True:
            f.seek(offset)
            head = f.read(3)
            if len(head) < 3:
                return
            length = struct.unpack(">H", head[1:3])[0]
            if length < 3:
                raise RawFileError("The ASTERIX file has a block shorter than its header.")
            index += 1
            yield index, offset
            offset += length


def _packet_at(f: BinaryIO, kind: str, order: str, offset: int) -> bytes:
    f.seek(offset)
    if kind == "pcap":
        rec = f.read(16)
        return f.read(struct.unpack(order + "I", rec[8:12])[0])
    if kind == "pcapng":
        block_type, _ = struct.unpack(order + "II", f.read(8))
        if block_type == PCAPNG_EPB:
            _iface, _hi, _lo, cap_len, _orig = struct.unpack(order + "IIIII", f.read(20))
            return f.read(cap_len)
        orig_len = struct.unpack(order + "I", f.read(4))[0]
        return f.read(orig_len)
    head = f.read(3)
    return head + f.read(struct.unpack(">H", head[1:3])[0] - 3)


def udp_ipv4(packet: bytes, link_type: int) -> bytes:
    """The IPv4 datagram inside a link-layer frame. Raise RawFileError when it is not UDP over IPv4.

    Every length is checked first, so a truncated frame (short snaplen) or other traffic is a
    RawFileError, never a struct.error.
    """
    not_udp = RawFileError("The packet is not UDP over IPv4.")
    if link_type == LINK_ETHERNET:
        pos = 12
        while True:
            if len(packet) < pos + 2:
                raise not_udp
            ether_type = struct.unpack(">H", packet[pos:pos + 2])[0]
            if ether_type in (0x8100, 0x88A8):  # VLAN tags
                pos += 4
                continue
            break
        if ether_type != 0x0800:
            raise not_udp
        ip = packet[pos + 2:]
    elif link_type == LINK_LINUX_SLL:
        if len(packet) < 16:
            raise not_udp
        ip = packet[16:]
    elif link_type in (LINK_RAW, LINK_RAW_IP):
        ip = packet
    else:
        raise RawFileError(f"Link type {link_type} is not supported.")
    if len(ip) < 20 or ip[0] >> 4 != 4 or ip[9] != 17:
        raise not_udp
    ihl = (ip[0] & 0x0F) * 4
    if ihl < 20 or len(ip) < ihl + 8:
        raise not_udp
    return ip


def udp_with_ends(packet: bytes, link_type: int) -> Tuple[bytes, Tuple[str, str]]:
    """(UDP payload, (src ip:port, dst ip:port)) of one packet. RawFileError when it is not UDP over IPv4."""
    ip = udp_ipv4(packet, link_type)  # checks that ip holds the full UDP header
    ihl = (ip[0] & 0x0F) * 4
    sport, dport = struct.unpack(">HH", ip[ihl:ihl + 4])
    src = ".".join(str(b) for b in ip[12:16]) + f":{sport}"
    dst = ".".join(str(b) for b in ip[16:20]) + f":{dport}"
    return ip[ihl + 8:], (src, dst)


def _udp_payload(packet: bytes, link_type: int) -> bytes:
    """Strip link, IPv4 and UDP headers."""
    ip = udp_ipv4(packet, link_type)
    return ip[(ip[0] & 0x0F) * 4 + 8:]


def read_block(path: str, record_index: int, offset: Optional[int]) -> bytes:
    """The ASTERIX bytes of one record. offset may be None; the file is then walked."""
    if not os.path.isfile(path):
        raise RawFileError("The recording file is no longer on this server.")
    try:
        with open(path, "rb") as f:
            kind, order, link_type = _format(f)
            if offset is None:
                offset = next((o for i, o in iter_offsets(f, kind, order) if i == record_index), None)
                if offset is None:
                    raise LookupError(record_index)
            packet = _packet_at(f, kind, order, offset)
    except (struct.error, IndexError):
        raise RawFileError("That record is cut short in the recording file.") from None
    return packet if kind == "raw" else _udp_payload(packet, link_type)


def packet_times(path: str, offsets: Sequence[Optional[int]]) -> List[Optional[datetime]]:
    """UTC capture time of the classic pcap packet at each byte offset, None where it cannot be read.

    Computed as the pipeline's walk_pcap does (seconds plus the sub-second field), so the Preview
    step shows the ts the telemetry row will get (BUG-005). pcapng and raw ASTERIX files, a
    missing file and an offset that is not readable give None: the preview must never fail on it.
    """
    times: List[Optional[datetime]] = [None] * len(offsets)
    try:
        with open(path, "rb") as f:
            magic = f.read(4)
            if magic not in PCAP_MAGICS:
                return times
            order, nano = PCAP_MAGICS[magic], magic in PCAP_NANO_MAGICS
            for i, offset in enumerate(offsets):
                if not isinstance(offset, int) or offset < 24:
                    continue
                f.seek(offset)
                rec = f.read(8)
                if len(rec) < 8:
                    continue
                sec, frac = struct.unpack(order + "II", rec)
                try:
                    times[i] = datetime.fromtimestamp(sec, timezone.utc) + timedelta(
                        microseconds=frac // 1000 if nano else frac)
                except (OverflowError, OSError, ValueError):
                    pass
    except OSError:
        pass
    return times
