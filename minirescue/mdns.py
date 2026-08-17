"""Tiny mDNS query for Cast devices, standard library only.

Used after the Wi-Fi step to confirm the speaker really did join the home
network, and to report the address it landed on.
"""

import socket
import struct
import time

MCAST_ADDR = "224.0.0.251"
MCAST_PORT = 5353
SERVICE = "_googlecast._tcp.local"


def _encode_name(name):
    out = b""
    for label in name.split("."):
        if label:
            out += bytes([len(label)]) + label.encode("ascii")
    return out + b"\x00"


def _build_query(name=SERVICE, qtype=12):
    header = struct.pack("!6H", 0, 0, 1, 0, 0, 0)  # standard query, 1 question
    return header + _encode_name(name) + struct.pack("!2H", qtype, 1)


def _read_name(data, offset, depth=0):
    """Decode a DNS name, following compression pointers."""
    labels = []
    if depth > 10:
        return "", offset
    while True:
        if offset >= len(data):
            break
        length = data[offset]
        if length == 0:
            offset += 1
            break
        if length & 0xC0 == 0xC0:
            if offset + 1 >= len(data):
                break
            pointer = ((length & 0x3F) << 8) | data[offset + 1]
            suffix, _ = _read_name(data, pointer, depth + 1)
            if suffix:
                labels.append(suffix)
            offset += 2
            return ".".join(labels), offset
        offset += 1
        labels.append(data[offset:offset + length].decode("utf-8", "replace"))
        offset += length
    return ".".join(labels), offset


def _parse(data):
    """Pull out (name -> {ip, txt}) from an mDNS response packet."""
    results = {}
    try:
        _, _, qdcount, ancount, nscount, arcount = struct.unpack("!6H", data[:12])
    except struct.error:
        return results

    offset = 12
    for _ in range(qdcount):
        _, offset = _read_name(data, offset)
        offset += 4

    records = []
    for _ in range(ancount + nscount + arcount):
        if offset >= len(data):
            break
        name, offset = _read_name(data, offset)
        if offset + 10 > len(data):
            break
        rtype, _rclass, _ttl, rdlength = struct.unpack("!2HIH", data[offset:offset + 10])
        offset += 10
        rdata = data[offset:offset + rdlength]
        rdata_start = offset
        offset += rdlength
        records.append((name, rtype, rdata, rdata_start))

    addresses = {}
    texts = {}
    services = {}

    for name, rtype, rdata, rdata_start in records:
        if rtype == 1 and len(rdata) == 4:  # A
            addresses[name] = socket.inet_ntoa(rdata)
        elif rtype == 16:  # TXT
            parts = {}
            i = 0
            while i < len(rdata):
                length = rdata[i]
                i += 1
                chunk = rdata[i:i + length].decode("utf-8", "replace")
                i += length
                if "=" in chunk:
                    key, value = chunk.split("=", 1)
                    parts[key] = value
            texts[name] = parts
        elif rtype == 33 and len(rdata) >= 6:  # SRV
            target, _ = _read_name(data, rdata_start + 6)
            services[name] = target

    for name in set(list(texts) + list(services)):
        if SERVICE not in name:
            continue
        txt = texts.get(name, {})
        target = services.get(name)
        ip = addresses.get(target) if target else None
        if ip is None and addresses:
            ip = next(iter(addresses.values()))
        results[name] = {
            "friendly_name": txt.get("fn"),
            "model": txt.get("md"),
            "id": txt.get("id"),
            "status": txt.get("rs"),
            "ip": ip,
        }
    return results


def discover(duration=5.0):
    """Listen for Cast devices on the current network."""
    found = {}
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        sock.settimeout(0.7)
        query = _build_query()
        deadline = time.time() + duration
        next_send = 0.0
        while time.time() < deadline:
            if time.time() >= next_send:
                try:
                    sock.sendto(query, (MCAST_ADDR, MCAST_PORT))
                except OSError:
                    pass
                next_send = time.time() + 1.5
            try:
                data, addr = sock.recvfrom(9000)
            except socket.timeout:
                continue
            except OSError:
                break
            for name, entry in _parse(data).items():
                if not entry.get("ip"):
                    entry["ip"] = addr[0]
                found[name] = entry
    finally:
        sock.close()
    return found
