"""Small pure Python subset of mmh3 used when Windows blocks native wheels.

The project only needs ``hash`` for FastEmbed's sparse helpers and ``hash64``
for Chroma's rendezvous hashing. Keeping these implementations in Python lets
the dense embedding path work on machines whose application control policy
blocks the unsigned mmh3 extension.
"""

from __future__ import annotations


_MASK32 = 0xFFFFFFFF
_MASK64 = 0xFFFFFFFFFFFFFFFF


def _bytes(value: str | bytes | bytearray | memoryview, encoding: str) -> bytes:
  if isinstance(value, str):
    return value.encode(encoding)
  return bytes(value)


def _signed(value: int, bits: int, signed: bool) -> int:
  if signed and value >= 1 << (bits - 1):
    return value - (1 << bits)
  return value


def _fmix32(value: int) -> int:
  value ^= value >> 16
  value = (value * 0x85EBCA6B) & _MASK32
  value ^= value >> 13
  value = (value * 0xC2B2AE35) & _MASK32
  value ^= value >> 16
  return value & _MASK32


def hash(
  value: str | bytes | bytearray | memoryview,
  seed: int = 0,
  signed: bool = True,
  x64arch: bool = True,
  encoding: str = "utf8",
) -> int:
  """Return the MurmurHash3 x86 32-bit hash, matching ``mmh3.hash``."""
  data = _bytes(value, encoding)
  h = seed & _MASK32
  c1, c2 = 0xCC9E2D51, 0x1B873593
  block_end = len(data) & ~3

  for offset in range(0, block_end, 4):
    k = int.from_bytes(data[offset : offset + 4], "little")
    k = (k * c1) & _MASK32
    k = ((k << 15) | (k >> 17)) & _MASK32
    k = (k * c2) & _MASK32
    h ^= k
    h = ((h << 13) | (h >> 19)) & _MASK32
    h = (h * 5 + 0xE6546B64) & _MASK32

  tail = data[block_end:]
  k = 0
  for index, byte in enumerate(tail):
    k |= byte << (8 * index)
  if tail:
    k = (k * c1) & _MASK32
    k = ((k << 15) | (k >> 17)) & _MASK32
    k = (k * c2) & _MASK32
    h ^= k

  h ^= len(data)
  return _signed(_fmix32(h), 32, signed)


def _fmix64(value: int) -> int:
  value ^= value >> 33
  value = (value * 0xFF51AFD7ED558CCD) & _MASK64
  value ^= value >> 33
  value = (value * 0xC4CEB9FE1A85EC53) & _MASK64
  value ^= value >> 33
  return value & _MASK64


def _rotl64(value: int, shift: int) -> int:
  return ((value << shift) | (value >> (64 - shift))) & _MASK64


def hash64(
  value: str | bytes | bytearray | memoryview,
  seed: int = 0,
  signed: bool = True,
  x64arch: bool = True,
  encoding: str = "utf8",
) -> tuple[int, int]:
  """Return the first two words of MurmurHash3 x64 128-bit output."""
  data = _bytes(value, encoding)
  h1 = h2 = seed & _MASK64
  c1, c2 = 0x87C37B91114253D5, 0x4CF5AD432745937F
  block_end = len(data) & ~15

  for offset in range(0, block_end, 16):
    k1 = int.from_bytes(data[offset : offset + 8], "little")
    k2 = int.from_bytes(data[offset + 8 : offset + 16], "little")

    k1 = (k1 * c1) & _MASK64
    k1 = _rotl64(k1, 31)
    k1 = (k1 * c2) & _MASK64
    h1 ^= k1
    h1 = _rotl64(h1, 27)
    h1 = (h1 + h2) & _MASK64
    h1 = (h1 * 5 + 0x52DCE729) & _MASK64

    k2 = (k2 * c2) & _MASK64
    k2 = _rotl64(k2, 33)
    k2 = (k2 * c1) & _MASK64
    h2 ^= k2
    h2 = _rotl64(h2, 31)
    h2 = (h2 + h1) & _MASK64
    h2 = (h2 * 5 + 0x38495AB5) & _MASK64

  tail = data[block_end:]
  if len(tail) > 8:
    k2 = int.from_bytes(tail[8:], "little")
    k2 = (k2 * c2) & _MASK64
    k2 = _rotl64(k2, 33)
    k2 = (k2 * c1) & _MASK64
    h2 ^= k2
  if tail:
    k1 = int.from_bytes(tail[:8], "little")
    k1 = (k1 * c1) & _MASK64
    k1 = _rotl64(k1, 31)
    k1 = (k1 * c2) & _MASK64
    h1 ^= k1

  h1 ^= len(data)
  h2 ^= len(data)
  h1 = (h1 + h2) & _MASK64
  h2 = (h2 + h1) & _MASK64
  h1 = _fmix64(h1)
  h2 = _fmix64(h2)
  h1 = (h1 + h2) & _MASK64
  h2 = (h2 + h1) & _MASK64
  return _signed(h1, 64, signed), _signed(h2, 64, signed)
