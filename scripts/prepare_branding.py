from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter


ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
SENTINEL = (255, 0, 255)


def remove_edge_white_background(source: Path, destination: Path) -> Image.Image:
    rgb_image = Image.open(source).convert("RGB")
    filled = rgb_image.copy()
    ImageDraw.floodfill(filled, (0, 0), SENTINEL, thresh=28)
    ImageDraw.floodfill(
        filled,
        (filled.width - 1, 0),
        SENTINEL,
        thresh=28,
    )
    ImageDraw.floodfill(
        filled,
        (0, filled.height - 1),
        SENTINEL,
        thresh=28,
    )
    ImageDraw.floodfill(
        filled,
        (filled.width - 1, filled.height - 1),
        SENTINEL,
        thresh=28,
    )

    sentinel_mask = Image.new("L", filled.size, 0)
    source_pixels = filled.load()
    mask_pixels = sentinel_mask.load()
    for y in range(filled.height):
        for x in range(filled.width):
            if source_pixels[x, y] == SENTINEL:
                mask_pixels[x, y] = 255

    # Expand by two source pixels to remove the anti-aliased white fringe while
    # retaining a soft edge that scales cleanly with LANCZOS.
    background_mask = sentinel_mask.filter(ImageFilter.MaxFilter(5))
    background_mask = background_mask.filter(ImageFilter.GaussianBlur(0.8))
    alpha = background_mask.point(lambda value: 255 - value)
    rgba = rgb_image.convert("RGBA")
    rgba.putalpha(alpha)
    destination.parent.mkdir(parents=True, exist_ok=True)
    rgba.save(destination, format="PNG", optimize=True)
    return rgba


def write_icon(source: Path, destination: Path) -> None:
    image = Image.open(source).convert("RGBA")
    if image.width != image.height:
        raise ValueError("icon source must be square")
    destination.parent.mkdir(parents=True, exist_ok=True)
    image.save(destination, format="ICO", sizes=[(size, size) for size in ICON_SIZES])


def write_wizard_images(
    logo: Image.Image,
    large_destination: Path,
    small_destination: Path,
) -> None:
    def compose(size: tuple[int, int], logo_size: int, destination: Path) -> None:
        canvas = Image.new("RGB", size, (27, 30, 37))
        glyph = logo.copy()
        glyph.thumbnail((logo_size, logo_size), Image.Resampling.LANCZOS)
        x = (size[0] - glyph.width) // 2
        y = max(8, (size[1] - glyph.height) // 2)
        canvas.paste(glyph, (x, y), glyph)
        destination.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(destination, format="BMP")

    compose((164, 314), 150, large_destination)
    compose((55, 55), 48, small_destination)


def prepare(root: Path) -> tuple[Path, Path, Path, Path]:
    logo_source = root / "assets" / "logo.jpg"
    icon_source = root / "assets" / "icon.png"
    if not logo_source.exists():
        raise FileNotFoundError(logo_source)
    if not icon_source.exists():
        raise FileNotFoundError(icon_source)
    build_dir = root / "build"
    transparent_logo = build_dir / "logo-transparent.png"
    icon_output = build_dir / "logo.ico"
    large_wizard = build_dir / "wizard-large.bmp"
    small_wizard = build_dir / "wizard-small.bmp"
    logo = remove_edge_white_background(logo_source, transparent_logo)
    write_icon(icon_source, icon_output)
    write_wizard_images(logo, large_wizard, small_wizard)
    return transparent_logo, icon_output, large_wizard, small_wizard


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
    )
    args = parser.parse_args()
    logo, icon, large_wizard, small_wizard = prepare(args.root.resolve())
    print(logo)
    print(icon)
    print(large_wizard)
    print(small_wizard)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
