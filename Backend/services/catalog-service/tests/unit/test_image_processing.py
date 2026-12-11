"""Traitement d'une photographie envoyée (ADR-038) : on n'accepte que de vraies images, réduites et débarrassées de leurs métadonnées ; tout le reste est refusé."""
import io

import pytest
from PIL import Image

from app.services.images import ImageRejected, process_image

LIMITS = dict(max_bytes=5_000_000, max_side=1600, max_pixels=40_000_000)


def encode(fmt: str, size=(640, 480), mode="RGB", color=(200, 30, 30), **save) -> bytes:
    out = io.BytesIO()
    Image.new(mode, size, color).save(out, fmt, **save)
    return out.getvalue()


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_a_real_image_is_accepted_and_always_reencoded_as_jpeg(fmt):
    result = process_image(encode(fmt), **LIMITS)
    assert result.source_format == fmt and (result.width, result.height) == (640, 480)
    with Image.open(io.BytesIO(result.content)) as back:
        assert back.format == "JPEG"


def test_a_large_image_is_reduced_never_enlarged():
    big = process_image(encode("JPEG", size=(4000, 3000)), **LIMITS)
    assert max(big.width, big.height) == 1600 and big.width / big.height == pytest.approx(4 / 3, rel=0.01)
    small = process_image(encode("JPEG", size=(200, 100)), **LIMITS)
    assert (small.width, small.height) == (200, 100)


def test_metadata_including_gps_position_is_stripped():
    exif = Image.Exif()
    exif[0x010F] = "AppareilSecret"                                  # fabricant
    exif[0x8825] = {1: "N", 2: (48.0, 51.0, 24.0), 3: "E", 4: (2.0, 21.0, 7.0)}   # position GPS
    original = encode("JPEG", exif=exif.tobytes())
    with Image.open(io.BytesIO(original)) as check:
        assert check.getexif(), "le fichier de départ porte bien des métadonnées"
    cleaned = process_image(original, **LIMITS)
    with Image.open(io.BytesIO(cleaned.content)) as back:
        assert not back.getexif() and b"AppareilSecret" not in cleaned.content and "exif" not in back.info


def test_transparency_is_flattened_on_white():
    result = process_image(encode("PNG", mode="RGBA", color=(0, 0, 0, 0)), **LIMITS)
    with Image.open(io.BytesIO(result.content)) as back:
        assert back.mode == "RGB" and all(c > 240 for c in back.getpixel((10, 10)))


@pytest.mark.parametrize("data,code", [
    (b"", "empty"),
    (b"GIF89a" + b"\x00" * 40, "invalid"),
    (b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", "invalid"),
    (b"MZ\x90\x00" + b"\x00" * 100, "invalid"),
    (b"ceci n'est pas une image" * 20, "invalid"),
])
def test_files_that_are_not_images_are_refused(data, code):
    with pytest.raises(ImageRejected) as e:
        process_image(data, **LIMITS)
    assert e.value.code == code


def test_a_gif_is_refused_as_unsupported_even_if_it_is_a_valid_image():
    with pytest.raises(ImageRejected) as e:
        process_image(encode("GIF"), **LIMITS)
    assert e.value.code == "unsupported"


def test_a_truncated_file_is_refused():
    with pytest.raises(ImageRejected) as e:
        process_image(encode("JPEG", size=(800, 600))[:400], **LIMITS)
    assert e.value.code == "invalid"


def test_the_size_limit_applies_before_any_decoding():
    with pytest.raises(ImageRejected) as e:
        process_image(encode("PNG", size=(1500, 1500)), max_bytes=1_000, max_side=1600, max_pixels=40_000_000)
    assert e.value.code == "too_large"


def test_a_decompression_bomb_is_refused_even_though_the_file_is_small():
    bomb = encode("PNG", size=(6000, 6000))                          # quelques ko, 36 millions de pixels une fois décompressée
    assert len(bomb) < 200_000
    with pytest.raises(ImageRejected) as e:
        process_image(bomb, max_bytes=5_000_000, max_side=1600, max_pixels=1_000_000)
    assert e.value.code == "invalid"


def test_an_image_followed_by_hidden_data_is_cleaned_by_the_reencoding():
    payload = b"<?php system($_GET['x']); ?>PK\x03\x04" * 5
    result = process_image(encode("JPEG") + payload, **LIMITS)
    assert b"system(" not in result.content and b"PK\x03\x04" not in result.content
