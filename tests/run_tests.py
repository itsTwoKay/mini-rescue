#!/usr/bin/env python3
"""Self-tests for Mini Rescue. Standard library only — no pip install needed.

Run with:  python3 tests/run_tests.py
"""

import base64
import json
import os
import socket
import struct
import sys
import threading
import http.server

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from minirescue import eureka, mdns, rsa_min  # noqa: E402

# A throwaway 1024-bit key used only by these tests, so we can decrypt what
# the encryption code produces and prove the round trip works.
TEST_SPKI_B64 = (
    "MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQCuPzY1TZCZmMp0zsNiGd2t3k2kmECPH/YV"
    "N/z5cn3g6DgMUty+RG4cFdX2ElmZ11oOUSHcVfph4SgTEt3NDXq4YiqOrp8yfFfJyZmgjoVU"
    "++9PrMewWJ9E8x1jpDwvX9E/3QmkiexbVlSIkChoaQoYiePtgC9T1HGDUkIxPls7jQIDAQAB"
)
TEST_N = 122360349014027372299683955717536664240189716686808918981197932627690919925406349426466693453535168912121355148774336350536509806672093934049677209650921865157854511123348101960742673159634369906916413141630084089603142433903073444441680262661059963325222032184709853165237273462231563315135724068758624091021
TEST_D = 100599971398962767204046125119738629210825980965235487931167233865530038717377129252130527437377084262674868518947446346943073704977429014975734431091001583019489998514502776084895187250103556978060577303685568863580196295856066474051322299057476378421817340230301820880394133989864475517625360623547985229185

FAILURES = []


def check(condition, label):
    if condition:
        print("  ok    %s" % label)
    else:
        print("  FAIL  %s" % label)
        FAILURES.append(label)


def rsa_decrypt(ciphertext_b64):
    """Undo PKCS#1 v1.5 with the test private key."""
    c = int.from_bytes(base64.b64decode(ciphertext_b64), "big")
    m = pow(c, TEST_D, TEST_N)
    k = (TEST_N.bit_length() + 7) // 8
    block = m.to_bytes(k, "big")
    assert block[0] == 0x00 and block[1] == 0x02, "bad padding header"
    return block[block.index(b"\x00", 2) + 1:].decode("utf-8")


def test_key_parsing():
    print("\nPublic key parsing")
    n, e = rsa_min.parse_public_key(TEST_SPKI_B64)
    check(n == TEST_N, "bare base64 SubjectPublicKeyInfo gives the right modulus")
    check(e == 65537, "exponent is 65537")

    pem = "-----BEGIN PUBLIC KEY-----\n"
    pem += "\n".join(TEST_SPKI_B64[i:i + 64] for i in range(0, len(TEST_SPKI_B64), 64))
    pem += "\n-----END PUBLIC KEY-----\n"
    n2, e2 = rsa_min.parse_public_key(pem)
    check((n2, e2) == (n, e), "PEM wrapping is accepted too")

    for bad in ("", "   ", "not base64 at all!!!", "AAAA"):
        try:
            rsa_min.parse_public_key(bad)
            check(False, "rejects junk key %r" % bad)
        except (rsa_min.DerError, ValueError):
            check(True, "rejects junk key %r" % bad)


def test_encryption_round_trip():
    print("\nPassword encryption")
    for password in ("hunter2", "p@ss word with spaces", "Ünicode-Ω-café", "x" * 100):
        cipher = rsa_min.encrypt_password(password, TEST_SPKI_B64)
        back = rsa_decrypt(cipher)
        check(back == password, "round trip: %r" % (password[:24] + ("..." if len(password) > 24 else "")))

    a = rsa_min.encrypt_password("same", TEST_SPKI_B64)
    b = rsa_min.encrypt_password("same", TEST_SPKI_B64)
    check(a != b, "padding is random, so identical passwords encrypt differently")

    try:
        rsa_min.encrypt_password("x" * 200, TEST_SPKI_B64)
        check(False, "over-long password is rejected")
    except ValueError:
        check(True, "over-long password is rejected")


def _dns_name(name):
    out = b""
    for label in name.split("."):
        if label:
            out += bytes([len(label)]) + label.encode()
    return out + b"\x00"


def test_mdns_parsing():
    print("\nmDNS response parsing")
    service = "_googlecast._tcp.local"
    instance = "Google-Home-Mini-abc123." + service
    host = "abc123.local"

    records = b""
    srv = struct.pack("!3H", 0, 0, 8009) + _dns_name(host)
    records += _dns_name(instance) + struct.pack("!2HIH", 33, 1, 120, len(srv)) + srv
    txt = b""
    for item in (b"id=abc123", "fn=Kitchen speaker".encode(), b"md=Google Home Mini"):
        txt += bytes([len(item)]) + item
    records += _dns_name(instance) + struct.pack("!2HIH", 16, 1, 120, len(txt)) + txt
    addr = socket.inet_aton("192.168.1.57")
    records += _dns_name(host) + struct.pack("!2HIH", 1, 1, 120, 4) + addr

    packet = struct.pack("!6H", 0, 0x8400, 0, 3, 0, 0) + records
    parsed = mdns._parse(packet)
    check(len(parsed) == 1, "one device parsed out of the packet")
    entry = list(parsed.values())[0]
    check(entry["ip"] == "192.168.1.57", "address extracted from the A record")
    check(entry["friendly_name"] == "Kitchen speaker", "friendly name extracted from TXT")
    check(entry["model"] == "Google Home Mini", "model extracted from TXT")

    check(mdns._parse(b"") == {}, "empty packet does not crash")
    check(mdns._parse(b"\x00" * 8) == {}, "truncated packet does not crash")
    check(mdns._parse(os.urandom(200)) is not None, "random bytes do not crash")

    query = mdns._build_query()
    check(query[:12] == struct.pack("!6H", 0, 0, 1, 0, 0, 0), "query header is a standard question")
    check(b"_googlecast" in query, "query asks for the Cast service")


class _FakeSpeaker(http.server.BaseHTTPRequestHandler):
    """Stands in for a Home Mini in setup mode, over plain HTTP (port 8008)."""

    received = {}

    INFO = {
        "name": "",
        "device_info": {
            "model_name": "Google Home Mini",
            "mac_address": "F4:F5:AA:BB:CC:DD",
            "public_key": TEST_SPKI_B64,
            "hardware_rev": "1.0",
        },
        "build_info": {"cast_build_revision": "1.56.500000"},
        # Mirrors what a real reset Home Mini reports before setup.
        "wifi": {"ssid": "", "wpa_state": 3, "wpa_configured": False},
        "net": {"ip_address": "192.168.255.249"},
        "setup_state": 10,
    }
    SCAN = [
        {"bssid": "5c:0a:11:22:33:44", "ssid": "MyHomeWiFi", "signal_level": -42,
         "wpa_auth": 7, "wpa_cipher": 4, "wpa_id": 0},
        {"bssid": "aa:bb:cc:dd:ee:ff", "ssid": "Neighbour", "signal_level": -80,
         "wpa_auth": 7, "wpa_cipher": 4},
    ]

    def log_message(self, *args):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/setup/eureka_info"):
            self._json(self.INFO)
        elif self.path.startswith("/setup/scan_results"):
            self._json(self.SCAN)
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        payload = json.loads(raw) if raw else {}
        if self.path.startswith("/setup/connect_wifi"):
            _FakeSpeaker.received = payload
        self._json({})


def test_end_to_end():
    print("\nFull conversation with a simulated speaker")
    server = http.server.HTTPServer(("127.0.0.1", 0), _FakeSpeaker)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    try:
        speaker = eureka.Speaker("127.0.0.1", port=port, use_tls=False, timeout=5)
        info = speaker.full_info()
        check(info.get("device_info", {}).get("model_name") == "Google Home Mini",
              "device details read back")

        text = eureka.describe(info)
        check("Google Home Mini" in text, "human-readable summary includes the model")
        check("waiting to be set up" in text, "setup state is translated into English")

        key = speaker.public_key(info)
        check(key == TEST_SPKI_B64, "public key found in the response")

        speaker.scan_wifi()
        networks = speaker.scan_results()
        check([n["ssid"] for n in networks] == ["MyHomeWiFi", "Neighbour"], "Wi-Fi scan parsed")

        cipher = rsa_min.encrypt_password("s3cret pass!", key)
        speaker.connect_wifi(networks[0], cipher)
        sent = _FakeSpeaker.received
        check(sent.get("ssid") == "MyHomeWiFi", "correct network sent")
        check(sent.get("bssid") == "5c:0a:11:22:33:44", "bssid passed through")
        check(sent.get("wpa_auth") == 7 and sent.get("wpa_cipher") == 4,
              "security settings passed through unchanged")
        check(rsa_decrypt(sent["enc_passwd"]) == "s3cret pass!",
              "the speaker can decrypt the password we sent")

        speaker.connect_wifi({"ssid": "OpenNet", "wpa_auth": 0, "wpa_cipher": 0}, None)
        check("enc_passwd" not in _FakeSpeaker.received, "open networks send no password field")

        speaker.save_wifi()
        check(True, "save_wifi accepted")

        # Watching the speaker join, using the states it really reports.
        status = eureka.connection_status(speaker)
        check(status["connected"] is False, "not yet connected while scanning")
        check(status["state_name"] == "scanning", "wpa_state 3 reads as 'scanning'")

        _FakeSpeaker.INFO["wifi"] = {
            "ssid": "MyHomeWiFi", "wpa_state": 10, "wpa_configured": True,
        }
        _FakeSpeaker.INFO["net"] = {"online": True}
        status = eureka.connection_status(speaker)
        check(status["connected"] is True, "connected state is detected")
        check(status["ssid"] == "MyHomeWiFi", "connected network name reported")

        _FakeSpeaker.INFO["wifi"] = {
            "ssid": "", "wpa_state": 0, "wpa_configured": True,
        }
        _FakeSpeaker.INFO["net"] = {"online": False}
        status = eureka.connection_status(speaker)
        check(status["connected"] is False, "failed attempt is not read as success")
        check(status["wpa_state"] in eureka.WPA_FAILED_STATES and status["configured"],
              "a configured-but-disconnected speaker counts as a failed attempt")
    finally:
        server.shutdown()


def test_unreachable_speaker():
    print("\nBehaviour when nothing is there")
    speaker = eureka.Speaker("127.0.0.1", port=1, use_tls=False, timeout=1)
    try:
        speaker.info()
        check(False, "a closed port raises a clear error")
    except eureka.SetupError as exc:
        check("Could not reach" in str(exc), "a closed port raises a clear error")

    found, _ = eureka.find_speaker(hosts=["127.0.0.1"], timeout=0.4)
    check(found is None, "find_speaker returns nothing rather than hanging")

    ips = eureka.candidate_ips()
    check("192.168.255.249" in ips, "the standard setup address is always probed")


def main():
    print("Mini Rescue self-tests")
    test_key_parsing()
    test_encryption_round_trip()
    test_mdns_parsing()
    test_end_to_end()
    test_unreachable_speaker()

    print("\n" + "-" * 50)
    if FAILURES:
        print("%d check(s) FAILED:" % len(FAILURES))
        for item in FAILURES:
            print("  - %s" % item)
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
