"""Whether bytes are a picture the library takes, judged by their content only."""

import io
import warnings

from PIL import Image

from content_factory.design_library.errors import InvalidDesign

MAX_PICTURE_BYTES = 8 * 1024 * 1024
MAX_PICTURE_PIXELS = 40_000_000
# Only these decoders are tried; the types a browser shows without running anything.
_SUFFIXES = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}
_REFUSAL = "the picture is not a whole PNG, JPEG or WebP image"


def picture_suffix(content: bytes) -> str:
    """The suffix for what the content is. Raises `InvalidDesign`."""
    if len(content) > MAX_PICTURE_BYTES:
        limit = MAX_PICTURE_BYTES // (1024 * 1024)
        raise InvalidDesign(f"the picture is larger than {limit} MB")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(content), formats=list(_SUFFIXES)) as image:
                width, height = image.size
                if width * height > MAX_PICTURE_PIXELS:
                    raise InvalidDesign("the picture has too many pixels")
                image.load()  # a cut-off file fails here
                return _SUFFIXES[image.format or ""]
    except InvalidDesign:
        raise
    except Exception:  # noqa: BLE001 - a decoder fails in many ways
        raise InvalidDesign(_REFUSAL) from None
