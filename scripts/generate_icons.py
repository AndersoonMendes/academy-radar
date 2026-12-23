"""Gera os ícones do PWA (radar branco sobre índigo) em frontend/public/icons.

Uso: cd backend && uv run python ../scripts/generate_icons.py
"""

from pathlib import Path

import pymupdf

INDIGO = (0x4F / 255, 0x46 / 255, 0xE5 / 255)
WHITE = (1, 1, 1)
OUT = Path(__file__).resolve().parent.parent / "frontend" / "public" / "icons"


def render(size: int, *, rounded: bool, scale: float) -> pymupdf.Pixmap:
    """scale: fração do lado ocupada pelo desenho (maskable precisa caber na zona segura)."""
    doc = pymupdf.open()
    page = doc.new_page(width=size, height=size)
    shape = page.new_shape()
    shape.draw_rect(page.rect, radius=0.22 if rounded else None)
    shape.finish(fill=INDIGO, color=None)

    c = pymupdf.Point(size / 2, size / 2)
    r = size * scale / 2
    # Varredura do radar (setor preenchido translúcido).
    shape.draw_sector(c, c + (0, -r), 70, fullSector=True)
    shape.finish(fill=WHITE, color=None, fill_opacity=0.35)
    # Anéis concêntricos.
    for frac in (1.0, 0.64, 0.28):
        shape.draw_circle(c, r * frac)
        shape.finish(color=WHITE, width=size * 0.035)
    # Ponteiro e alvo.
    shape.draw_line(c, c + (0, -r))
    shape.finish(color=WHITE, width=size * 0.035, lineCap=1)
    shape.draw_circle(c + (r * 0.46, -r * 0.46), size * 0.045)
    shape.finish(fill=WHITE, color=None)
    shape.commit()
    return page.get_pixmap(alpha=rounded)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    targets = {
        "icon-192.png": (192, True, 0.72),
        "icon-512.png": (512, True, 0.72),
        "icon-maskable-512.png": (512, False, 0.56),
        "apple-touch-icon.png": (180, False, 0.62),
    }
    for name, (size, rounded, scale) in targets.items():
        render(size, rounded=rounded, scale=scale).save(OUT / name)
        print("gerado", OUT / name)


if __name__ == "__main__":
    main()
