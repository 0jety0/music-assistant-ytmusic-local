"""Drop library images that point to a file that is gone.

When a file moves (beets sorts the library every night), Music Assistant adds the
image at the new path but keeps the old one first: it merges image lists instead of
replacing them. The web UI falls back to the next image, but the players (Cast, the
apps, the player bar) take the first one and show no cover. The provider removes
these images regularly (see provider._clean_library_images).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


def without_missing_images(images: list[Any], local_dirs: dict[str, Path]) -> list[Any]:
    """Return the images, without the local ones whose file no longer exists.

    images are Music Assistant MediaItemImage objects (provider, path, remotely_accessible).
    local_dirs maps a local file provider instance to its music folder; images of other
    providers, and URLs, are kept as they are.
    """
    return [image for image in images if not _is_missing(image, local_dirs)]


def _is_missing(image: Any, local_dirs: dict[str, Path]) -> bool:
    base = local_dirs.get(image.provider)
    if base is None or image.remotely_accessible:
        return False
    return not (base / image.path).exists()
