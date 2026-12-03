# server/image_modes.py
"""Suvalise sisendpildi viimine JPEG-iks kõlbavale kujule (8-bit RGB või L).

Paljas `img.convert("RGB")` on kolmel juhul vale:
- 16-bit halltoon (`I;16`, nt arhiiviskänneri TIFF) KÄRBITAKSE 255-le → leht on
  täiesti valge;
- EXIF-i `Orientation` jääb rakendamata → silti kasutanud kaamera/skänneri leht
  on külili (TIFF-il rakendab Pillow 13 sildi juba laadimisel ise);
- läbipaistvus kaob ja läbipaistev ala jääb mustaks.
"""
from __future__ import annotations

from PIL import Image, ImageOps

_SIXTEEN_BIT_MODES = ("I;16", "I;16B", "I;16L", "I;16N", "I")
_ORIENTATION = 0x0112


def reject_broken_tiff_orientation(img: Image.Image) -> None:
    """Viskab ValueError, kui Pillow dekodeeriks TIFF-i rikutuna.

    Pillow 13.0.0 loeb TIHENDAMATA TIFF-i, mille `Orientation` on 5–8 (90°
    pööre), valesti: suurus jääb pööramata ja sisu on segamini. LZW/deflate ja
    pöörded 2–4 on korras. Kutsu ENNE `load()`-i (silt kaob laadimisel).
    """
    if img.format != "TIFF":
        return
    if img.tag_v2.get(_ORIENTATION) in (5, 6, 7, 8) and img.info.get("compression") == "raw":
        raise ValueError(
            "Tihendamata TIFF pööramissildiga (90°) ei ole toetatud — salvesta pilt "
            "LZW-tihendusega või pööra see enne üleslaadimist."
        )


def normalize_image_mode(img: Image.Image) -> Image.Image:
    """EXIF-i pööre + režiim RGB või L. Mõõtu ei muuda."""
    img = ImageOps.exif_transpose(img)
    mode = img.mode
    if mode in _SIXTEEN_BIT_MODES:
        # 16-bit halltoon → 8-bit: lineaarne skaala, mitte kärpimine.
        return img.convert("I").point(lambda v: v * (1 / 256)).convert("L")
    if mode in ("F", "1"):
        return img.convert("L")
    if mode in ("RGBA", "LA", "PA") or (mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.getchannel("A"))
        return bg
    if mode not in ("RGB", "L"):
        return img.convert("RGB")
    return img
