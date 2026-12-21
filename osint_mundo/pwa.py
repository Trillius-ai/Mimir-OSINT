"""Ícones PWA gerados deterministicamente, sem assets binários no repo.

O manifest precisa de PNG 192/512 para instalação fiável. Gerar os ícones
com a biblioteca padrão mantém o clone leve e evita ficheiros binários cuja
proveniência seria difícil de auditar. O desenho fica dentro da zona segura
maskable: fundo escuro, moldura e um M pixelizado centrado.
"""
import struct
import zlib
from functools import lru_cache

_BACKGROUND = (2, 8, 6)
_PANEL = (4, 18, 12)
_ACCENT = (0, 255, 136)
_CYAN = (0, 229, 255)
_M = (
    "10001",
    "11011",
    "10101",
    "10101",
    "10001",
    "10001",
    "10001",
)


def _chunk(kind, payload):
    return (struct.pack(">I", len(payload)) + kind + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))


@lru_cache(maxsize=4)
def png_icon(size):
    """PNG RGB quadrado (192 ou 512 na prática), determinístico."""
    if size < 48 or size > 1024:
        raise ValueError("icon size out of range")
    margin = max(4, size // 12)
    border = max(2, size // 64)
    # M ocupa cerca de metade da largura: seguro para máscaras circulares.
    cell = max(2, size // 14)
    glyph_w = cell * len(_M[0])
    glyph_h = cell * len(_M)
    glyph_x = (size - glyph_w) // 2
    glyph_y = (size - glyph_h) // 2
    rows = []
    for y in range(size):
        row = bytearray(b"\x00")
        for x in range(size):
            pixel = _BACKGROUND
            if margin <= x < size - margin and margin <= y < size - margin:
                pixel = _PANEL
                if (x < margin + border or x >= size - margin - border
                        or y < margin + border or y >= size - margin - border):
                    pixel = _ACCENT
            gx, gy = (x - glyph_x) // cell, (y - glyph_y) // cell
            if 0 <= gy < len(_M) and 0 <= gx < len(_M[0]) and _M[gy][gx] == "1":
                pixel = _CYAN if gy == 0 else _ACCENT
            row.extend(pixel)
        rows.append(bytes(row))
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr)
            + _chunk(b"IDAT", zlib.compress(b"".join(rows), 9))
            + _chunk(b"IEND", b""))
