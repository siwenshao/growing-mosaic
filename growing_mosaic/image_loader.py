"""Bounded in-memory decode and proportional cover/center crop."""
from io import BytesIO
import warnings

from PIL import Image, ImageOps
from growing_mosaic_feasibility.commons import RetrievalError


def cover_center_crop(image, size):
    # ImageOps.fit uses a source crop box and one resize, avoiding a gigantic
    # intermediate image when a panorama must fill a relatively square tile.
    target_ratio = size[0] / size[1]
    crop_width = min(image.width, image.height * target_ratio)
    crop_height = min(image.height, image.width / target_ratio)
    enlarge = crop_width < size[0] or crop_height < size[1]
    method = Image.Resampling.NEAREST if enlarge else Image.Resampling.LANCZOS
    return ImageOps.fit(image, size, method=method, centering=(.5, .5))


def prepare_tile(raw, size, max_bytes=2_000_000, max_pixels=4_000_000):
    if len(raw) > max_bytes:
        raise RetrievalError("download_size_limit")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw)) as image:
                if image.format not in ("JPEG", "PNG"):
                    raise RetrievalError("invalid_image_format")
                if image.width * image.height > max_pixels:
                    raise RetrievalError("decoded_pixel_limit")
                image.load()
                if image.mode in ("RGBA", "LA") or "transparency" in image.info:
                    rgba = image.convert("RGBA")
                    rgb = Image.new("RGB", image.size, "white")
                    rgb.paste(rgba, mask=rgba.getchannel("A"))
                else:
                    rgb = image.convert("RGB")
                return cover_center_crop(rgb, size).tobytes()
    except RetrievalError:
        raise
    except Exception as exc:
        raise RetrievalError(f"decode_failure:{type(exc).__name__}") from exc
