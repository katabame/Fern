from fern.hashing import curseforge_fingerprint, murmur2


def murmur2_reference(data: bytes, seed: int) -> int:
    """Straight byte-by-byte port of the C reference implementation."""
    m, mask = 0x5BD1E995, 0xFFFFFFFF
    length = len(data)
    h = (seed ^ length) & mask
    i = 0
    while length >= 4:
        k = data[i] | data[i + 1] << 8 | data[i + 2] << 16 | data[i + 3] << 24
        k = (k * m) & mask
        k ^= k >> 24
        k = (k * m) & mask
        h = ((h * m) & mask) ^ k
        i += 4
        length -= 4
    if length == 3:
        h ^= data[i + 2] << 16
    if length >= 2:
        h ^= data[i + 1] << 8
    if length >= 1:
        h ^= data[i]
        h = (h * m) & mask
    h ^= h >> 13
    h = (h * m) & mask
    h ^= h >> 15
    return h


def test_murmur2_matches_reference():
    for n in range(0, 40):
        data = bytes((i * 37 + 11) % 256 for i in range(n))
        assert murmur2(data, 1) == murmur2_reference(data, 1)


def test_fingerprint_ignores_whitespace(tmp_path):
    a = tmp_path / "a.jar"
    b = tmp_path / "b.jar"
    a.write_bytes(b"hello world\n\tfoo")
    b.write_bytes(b"helloworldfoo")
    assert curseforge_fingerprint(a) == curseforge_fingerprint(b) == murmur2(b"helloworldfoo", 1)
