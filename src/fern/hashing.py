"""File hashing: SHA-1 for Modrinth/CurseForge, SHA-256 for Hangar, MurmurHash2 for CurseForge fingerprints."""

import hashlib
import struct
from pathlib import Path

_M = 0x5BD1E995
_MASK = 0xFFFFFFFF
_WHITESPACE = bytes((9, 10, 13, 32))


def _digest(path: Path, algo: str) -> str:
    h = hashlib.new(algo)
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha1_file(path: Path) -> str:
    return _digest(path, "sha1")


def sha256_file(path: Path) -> str:
    return _digest(path, "sha256")


def sha512_file(path: Path) -> str:
    return _digest(path, "sha512")


def murmur2(data: bytes, seed: int = 1) -> int:
    length = len(data)
    h = (seed ^ length) & _MASK
    blocks = length // 4
    for (k,) in struct.iter_unpack("<I", data[: blocks * 4]):
        k = (k * _M) & _MASK
        k ^= k >> 24
        k = (k * _M) & _MASK
        h = (h * _M) & _MASK
        h ^= k
    tail = data[blocks * 4 :]
    rem = len(tail)
    if rem == 3:
        h ^= tail[2] << 16
    if rem >= 2:
        h ^= tail[1] << 8
    if rem >= 1:
        h ^= tail[0]
        h = (h * _M) & _MASK
    h ^= h >> 13
    h = (h * _M) & _MASK
    h ^= h >> 15
    return h


def curseforge_fingerprint(path: Path) -> int:
    """CurseForge's file fingerprint: MurmurHash2 (seed 1) over the file with whitespace bytes removed."""
    data = path.read_bytes().translate(None, _WHITESPACE)
    return murmur2(data, 1)
