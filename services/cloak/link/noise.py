"""The Noise Protocol Framework (noiseprotocol.org, revision 34), pre-shared-key patterns.

Phones use P-256 because every phone browser can keep such a key where not even the
app can read it out (WebCrypto, non-extractable). FIDO's phone sign-in uses Noise with
the same primitives. X25519 is here so tests can check this file against another
implementation of the specification.

  Pairing   Noise_XXpsk0_P256_AESGCM_SHA256   the one-time code on the screen is the key
  Sessions  Noise_KKpsk0_P256_AESGCM_SHA256   both sides prove who they are; new keys every time
"""
from __future__ import annotations

import hashlib
import hmac
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import serialization as ser
from cryptography.hazmat.primitives.asymmetric import ec, x25519
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# pattern -> (keys both already know, messages)
PATTERNS = {
    "XXpsk0": ((), (("psk", "e"), ("e", "ee", "s", "es"), ("s", "se"))),
    "KKpsk0": (("i", "r"), (("psk", "e", "es", "ss"), ("e", "ee", "se"))),
}


class NoiseError(Exception):
    """The message wasn't made by who it should be, or was changed on the way."""


class P256:
    name, publen = "P256", 65

    @staticmethod
    def generate() -> ec.EllipticCurvePrivateKey:
        return ec.generate_private_key(ec.SECP256R1())

    @staticmethod
    def public(k: ec.EllipticCurvePrivateKey) -> bytes:
        return k.public_key().public_bytes(ser.Encoding.X962, ser.PublicFormat.UncompressedPoint)

    @staticmethod
    def dh(k: ec.EllipticCurvePrivateKey, pub: bytes) -> bytes:
        # from_encoded_point refuses points that aren't on the curve
        return k.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), pub))


class X25519:
    name, publen = "25519", 32
    generate = staticmethod(x25519.X25519PrivateKey.generate)

    @staticmethod
    def public(k: x25519.X25519PrivateKey) -> bytes:
        return k.public_key().public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw)

    @staticmethod
    def dh(k: x25519.X25519PrivateKey, pub: bytes) -> bytes:
        return k.exchange(x25519.X25519PublicKey.from_public_bytes(pub))


def _hmac(key: bytes, data: bytes) -> bytes:
    return hmac.new(key, data, hashlib.sha256).digest()


def hkdf(ck: bytes, data: bytes, n: int) -> list[bytes]:
    tmp, out, last = _hmac(ck, data), [], b""
    for i in range(1, n + 1):
        last = _hmac(tmp, last + bytes([i]))
        out.append(last)
    return out


def nonce(n: int) -> bytes:
    return b"\0\0\0\0" + n.to_bytes(8, "big")


class Handshake:
    def __init__(self, pattern: str, initiator: bool, psk: bytes, s: Any, rs: bytes | None = None,
                 prologue: bytes = b"", curve=P256, e: Any = None):
        pre, self.messages = PATTERNS[pattern]
        self.initiator, self.psk, self.s, self.rs, self.curve = initiator, psk, s, rs, curve
        self.e, self.re, self.step = e, None, 0
        if len(psk) != 32:
            raise ValueError("the pre-shared key must be 32 bytes")
        name = f"Noise_{pattern}_{curve.name}_AESGCM_SHA256".encode()
        self.h = name.ljust(32, b"\0") if len(name) <= 32 else hashlib.sha256(name).digest()
        self.ck, self.k, self.n = self.h, None, 0
        self._mix_hash(prologue)
        for who in pre:
            self._mix_hash(curve.public(s) if (who == "i") == initiator else rs)

    # -- symmetric state
    def _mix_hash(self, data: bytes) -> None:
        self.h = hashlib.sha256(self.h + data).digest()

    def _mix_key(self, data: bytes) -> None:
        self.ck, self.k = hkdf(self.ck, data, 2)
        self.n = 0

    def _mix_key_and_hash(self, data: bytes) -> None:
        self.ck, t, self.k = hkdf(self.ck, data, 3)
        self._mix_hash(t)
        self.n = 0

    def _seal(self, plain: bytes) -> bytes:
        out = plain
        if self.k:
            out = AESGCM(self.k).encrypt(nonce(self.n), plain, self.h)
            self.n += 1
        self._mix_hash(out)
        return out

    def _open(self, data: bytes) -> bytes:
        out = data
        if self.k:
            try:
                out = AESGCM(self.k).decrypt(nonce(self.n), data, self.h)
            except InvalidTag:
                raise NoiseError("can't be opened") from None
            self.n += 1
        self._mix_hash(data)
        return out

    def _dh(self, token: str) -> None:
        # "es" is the initiator's ephemeral key with the responder's static key, and so on
        mine, theirs = token if self.initiator else reversed(token)
        pub = self.re if theirs == "e" else self.rs
        try:
            self._mix_key(self.curve.dh(self.e if mine == "e" else self.s, pub))
        except ValueError:
            raise NoiseError("bad key") from None

    # -- messages
    @property
    def done(self) -> bool:
        return self.step >= len(self.messages)

    @property
    def my_turn(self) -> bool:
        return (self.step % 2 == 0) == self.initiator

    def write(self, payload: bytes = b"") -> bytes:
        if self.done or not self.my_turn:
            raise NoiseError("not our turn")
        out = b""
        for t in self.messages[self.step]:
            if t == "psk":
                self._mix_key_and_hash(self.psk)
            elif t == "e":
                self.e = self.e or self.curve.generate()
                pub = self.curve.public(self.e)
                out += pub
                self._mix_hash(pub)
                self._mix_key(pub)          # psk patterns
            elif t == "s":
                out += self._seal(self.curve.public(self.s))
            else:
                self._dh(t)
        self.step += 1
        return out + self._seal(payload)

    def read(self, msg: bytes) -> bytes:
        if self.done or self.my_turn:
            raise NoiseError("not their turn")
        for t in self.messages[self.step]:
            if t == "psk":
                self._mix_key_and_hash(self.psk)
            elif t == "e":
                self.re, msg = msg[:self.curve.publen], msg[self.curve.publen:]
                if len(self.re) != self.curve.publen:
                    raise NoiseError("too short")
                self._mix_hash(self.re)
                self._mix_key(self.re)
            elif t == "s":
                n = self.curve.publen + 16
                self.rs, msg = self._open(msg[:n]), msg[n:]
            else:
                self._dh(t)
        self.step += 1
        return self._open(msg)

    def split(self) -> tuple[bytes, bytes]:
        """(key for sending, key for receiving)"""
        if not self.done:
            raise NoiseError("the handshake isn't finished")
        a, b = hkdf(self.ck, b"", 2)
        return (a, b) if self.initiator else (b, a)


class Channel:
    """Messages after the handshake. Relays may drop, repeat or reorder them, so each carries
    its number: used once as the AES-GCM nonce, and refused if it was seen before."""
    WINDOW = 2048

    def __init__(self, keys: tuple[bytes, bytes]):
        self._tx, self._rx = AESGCM(keys[0]), AESGCM(keys[1])
        self.sent, self._top, self._seen = 0, -1, 0

    def seal(self, plain: bytes, header: bytes = b"") -> tuple[int, bytes]:
        n = self.sent
        self.sent += 1
        return n, self._tx.encrypt(nonce(n), plain, header)

    def open(self, n: int, data: bytes, header: bytes = b"") -> bytes | None:
        """None for a repeat; NoiseError if it isn't genuine."""
        if n <= self._top - self.WINDOW or (n <= self._top and self._seen >> (self._top - n) & 1):
            return None
        try:
            out = self._rx.decrypt(nonce(n), data, header)
        except InvalidTag:
            raise NoiseError("can't be opened") from None
        if n > self._top:
            shift = min(n - self._top, self.WINDOW)
            self._seen = (self._seen << shift | 1) & ((1 << self.WINDOW) - 1)
            self._top = n
        else:
            self._seen |= 1 << (self._top - n)
        return out
