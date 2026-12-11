"""Validation et normalisation d'une photographie envoyée (ADR-038).

On ne fait JAMAIS confiance au type annoncé par le navigateur : Pillow ouvre le fichier, vérifie qu'il s'agit bien d'un JPEG, d'un PNG ou d'un WebP, puis l'image est
RÉENCODÉE en JPEG (réduite à `max_side`) : cela supprime les métadonnées (EXIF, position GPS), les fichiers piégés à double format et les contenus actifs (SVG, scripts).
"""
from __future__ import annotations

import io
import warnings
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
REPRESENTATIONS = {"instance", "model", "family"}      # voir docs/assets/README.md : exemplaire réel, modèle exact, illustration d'une famille


class ImageRejected(Exception):
    """Fichier refusé : `code` (stable, pour l'interface et les tests) et `message` (lisible)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


@dataclass(frozen=True)
class ProcessedImage:
    content: bytes
    width: int
    height: int
    source_format: str


def process_image(data: bytes, *, max_bytes: int, max_side: int, max_pixels: int) -> ProcessedImage:
    if not data:
        raise ImageRejected("empty", "Le fichier est vide.")
    if len(data) > max_bytes:
        raise ImageRejected("too_large", f"Le fichier dépasse {max_bytes // 1_000_000} Mo.")
    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)             # au-delà du plafond : refus, pas seulement un avertissement
            with Image.open(io.BytesIO(data)) as probe:
                if probe.format not in ALLOWED_FORMATS:
                    raise ImageRejected("unsupported", "Format non pris en charge : JPEG, PNG ou WebP.")
                probe.verify()                                                          # détecte un fichier tronqué ou corrompu
            with Image.open(io.BytesIO(data)) as image:
                source_format = image.format or "?"
                image = ImageOps.exif_transpose(image)                                  # applique l'orientation EXIF avant de supprimer les métadonnées
                image.load()
                if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
                    flat = Image.new("RGB", image.size, (255, 255, 255))                # transparence : fond blanc
                    flat.paste(image.convert("RGBA"), mask=image.convert("RGBA").split()[-1])
                    image = flat
                else:
                    image = image.convert("RGB")
                image.thumbnail((max_side, max_side))                                   # réduit seulement
                out = io.BytesIO()
                image.save(out, "JPEG", quality=85, optimize=True, progressive=True)    # aucune métadonnée n'est recopiée
                return ProcessedImage(out.getvalue(), image.width, image.height, source_format)
    except ImageRejected:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ImageRejected("invalid", "Ce fichier n'est pas une image valide (ou elle est démesurée).") from None
    except (OSError, ValueError, SyntaxError):
        raise ImageRejected("invalid", "Ce fichier est corrompu ou illisible.") from None
