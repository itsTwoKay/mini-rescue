"""Minimal RSA PKCS#1 v1.5 encryption, pure standard library.

The Google Home / Chromecast setup API hands out an RSA public key and expects
the Wi-Fi password encrypted with it (PKCS#1 v1.5 padding, base64 encoded).
Doing this without a crypto dependency keeps the packaged app small and makes
the build reproducible on any machine.
"""

import base64
import os


class DerError(ValueError):
    pass


class _Der:
    """Tiny DER reader. Only what's needed to pull n and e out of a key."""

    def __init__(self, data: bytes):
        self.data = data
        self.i = 0

    def _byte(self) -> int:
        if self.i >= len(self.data):
            raise DerError("unexpected end of DER data")
        b = self.data[self.i]
        self.i += 1
        return b

    def read_tlv(self):
        """Return (tag, contents) and advance past the element."""
        tag = self._byte()
        length = self._byte()
        if length & 0x80:
            count = length & 0x7F
            if count == 0 or count > 4:
                raise DerError("unsupported DER length encoding")
            length = 0
            for _ in range(count):
                length = (length << 8) | self._byte()
        end = self.i + length
        if end > len(self.data):
            raise DerError("DER element runs past end of data")
        contents = self.data[self.i:end]
        self.i = end
        return tag, contents

    def at_end(self) -> bool:
        return self.i >= len(self.data)


def _int(raw: bytes) -> int:
    return int.from_bytes(raw, "big")


def parse_public_key(key_text: str):
    """Accept a PEM block or a bare base64 DER key. Return (n, e).

    Handles both X.509 SubjectPublicKeyInfo (what eureka_info usually returns)
    and raw PKCS#1 RSAPublicKey.
    """
    if not key_text or not key_text.strip():
        raise DerError("empty public key")

    cleaned = "".join(
        line.strip()
        for line in key_text.strip().splitlines()
        if "-----" not in line
    )
    try:
        der = base64.b64decode(cleaned, validate=False)
    except Exception as exc:  # pragma: no cover - defensive
        raise DerError("public key is not valid base64: %s" % exc)

    outer = _Der(der)
    tag, contents = outer.read_tlv()
    if tag != 0x30:
        raise DerError("expected a DER SEQUENCE at the start of the key")

    inner = _Der(contents)
    tag, first = inner.read_tlv()

    if tag == 0x02:
        # PKCS#1: SEQUENCE { INTEGER n, INTEGER e }
        tag2, second = inner.read_tlv()
        if tag2 != 0x02:
            raise DerError("expected INTEGER for the RSA exponent")
        return _int(first), _int(second)

    if tag == 0x30:
        # SubjectPublicKeyInfo: SEQUENCE { AlgorithmIdentifier, BIT STRING }
        tag2, bits = inner.read_tlv()
        if tag2 != 0x03:
            raise DerError("expected a BIT STRING holding the RSA key")
        if not bits or bits[0] != 0x00:
            raise DerError("unexpected unused-bit count in key BIT STRING")
        keyseq = _Der(bits[1:])
        tag3, seq = keyseq.read_tlv()
        if tag3 != 0x30:
            raise DerError("expected a SEQUENCE inside the key BIT STRING")
        pair = _Der(seq)
        tagn, n_raw = pair.read_tlv()
        tage, e_raw = pair.read_tlv()
        if tagn != 0x02 or tage != 0x02:
            raise DerError("expected two INTEGERs (modulus and exponent)")
        return _int(n_raw), _int(e_raw)

    raise DerError("unrecognised public key structure")


def encrypt_pkcs1v15(message: bytes, n: int, e: int) -> bytes:
    """Standard PKCS#1 v1.5 type-2 encryption block."""
    k = (n.bit_length() + 7) // 8
    if len(message) > k - 11:
        raise ValueError(
            "password is too long for this speaker's key (max %d characters)"
            % (k - 11)
        )

    pad_len = k - len(message) - 3
    padding = bytearray()
    while len(padding) < pad_len:
        # PKCS#1 v1.5 padding bytes must all be non-zero.
        padding.extend(b for b in os.urandom(pad_len) if b != 0)
    padding = bytes(padding[:pad_len])

    block = b"\x00\x02" + padding + b"\x00" + message
    m = int.from_bytes(block, "big")
    if m >= n:
        raise ValueError("encoded message is not smaller than the modulus")
    c = pow(m, e, n)
    return c.to_bytes(k, "big")


def encrypt_password(password: str, public_key: str) -> str:
    """Encrypt a Wi-Fi password for /setup/connect_wifi. Returns base64."""
    n, e = parse_public_key(public_key)
    cipher = encrypt_pkcs1v15(password.encode("utf-8"), n, e)
    return base64.b64encode(cipher).decode("ascii")
