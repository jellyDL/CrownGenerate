#!/usr/bin/env python3
"""Assemble Fig. 8 from the original distance maps, without rescaling the crowns.

Run python step3_merge_imgs.py for the manuscript layout. Use --folders to
change the order of cases and -o to render a separate preview.
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path

from matplotlib import colormaps
from PIL import Image, ImageChops, ImageDraw, ImageFont


SCRIPT_DIR = Path(__file__).resolve().parent
COLUMNS = (
    ("Reference crown", "gt"),
    ("Single-stage", "ablation_match"),
    ("Two-stage", "our"),
)
# Camera 1 faces distal for the premolar (FDI 15), mesial for the molar (FDI 46).
# Keep the camera order attached to the case even when --folders is reversed.
CASE_VIEWS = {
    "01bd10c4-0849-5ad8-a874-3be804541e00": ("Premolar", (("Mesial", "2"), ("Distal", ""))),
    "000b8258-0e4a-5d78-8187-e1c5621492be": ("Molar", (("Mesial", ""), ("Distal", "2"))),
}
# 表头、牙位分组和病例间分隔线按层次逐渐变浅。
HEADER_RULE = "#A5ACB2"
LABEL_RULE = "#BDC4CA"
CASE_RULE = "#C6CDD2"


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    paths = (("/System/Library/Fonts/Supplemental/Arial Bold.ttf", "DejaVuSans-Bold.ttf")
             if bold else ("/System/Library/Fonts/Supplemental/Arial.ttf", "DejaVuSans.ttf"))
    for path in paths:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def load_cases(root: Path, folders: list[str] | None):
    if folders:
        paths = [root / name.strip() for name in folders]
    else:
        paths = sorted((p for p in root.iterdir() if p.is_dir()
                        and not p.name.startswith(".") and p.name != "__pycache__"), reverse=True)
    cases = []
    for folder in paths:
        if not folder.is_dir():
            raise ValueError(f"case folder does not exist: {folder}")
        # Do not infer anatomical directions for cameras that have not been checked.
        fallback = (f"Case {len(cases) + 1}", (("View 1", ""), ("View 2", "2")))
        label, views = CASE_VIEWS.get(folder.name, fallback)
        paths_by_view = [[folder / f"{stem}_heatmap{suffix}.png" for _, stem in COLUMNS]
                         for _, suffix in views]
        missing = [str(p) for paths_in_row in paths_by_view for p in paths_in_row if not p.is_file()]
        if missing:
            if folders:
                raise ValueError("missing images: " + ", ".join(missing))
            print(f"skip {folder.name}: missing images")
            continue
        rows = []
        for (view, _), files in zip(views, paths_by_view):
            tiles = []
            for path in files:
                with Image.open(path) as image:
                    tiles.append(image.convert("RGB"))
            rows.append((view, tiles))
        cases.append((label, rows))
    if not cases:
        raise ValueError(f"no complete case blocks found in {root}")
    return cases


def row_crop_bounds(rows, tile_height: int, padding: int) -> tuple[int, int]:
    """One common vertical crop preserves alignment across all six images of a case."""
    top, bottom = tile_height, 0
    for _, tiles in rows:
        for tile in tiles:
            foreground = ImageChops.difference(tile, Image.new("RGB", tile.size, "white")).getbbox()
            if foreground is not None:
                offset = (tile_height - tile.height) // 2
                top = min(top, offset + foreground[1])
                bottom = max(bottom, offset + foreground[3])
    if top >= bottom:
        return 0, tile_height
    return max(0, top - padding), min(tile_height, bottom + padding)


def draw_colorbar(draw, x, y, length, thickness, labels, font, tick_length, unit_y):
    """Use the original jet_r lookup table with blue at the top and red at the bottom."""
    cmap = colormaps["jet_r"]
    for index in range(length):
        color = tuple(round(c * 255) for c in cmap(1 - index / (length - 1))[:3])
        draw.line((x, y + index, x + thickness - 1, y + index), fill=color)
    draw.rectangle((x, y, x + thickness - 1, y + length - 1), outline="black")
    label_x = x + thickness + 2 * tick_length
    draw.text(((x + label_x + font.getlength(labels[-1])) / 2, unit_y),
              "(mm)", font=font, fill="black", anchor="mm")
    for i, label in enumerate(labels):
        tick_y = y + round((length - 1) * (1 - i / (len(labels) - 1)))
        draw.line((x + thickness, tick_y, x + thickness + tick_length, tick_y),
                  fill="black", width=max(1, round(font.size * .04)))
        draw.text((label_x, tick_y), label, font=font, fill="black", anchor="lm")


def compose(cases, args) -> Image.Image:
    header_font = load_font(args.font_size, bold=True)
    block_font = load_font(args.block_font_size, bold=args.block_bold)
    view_font = load_font(args.view_font_size)
    bar_font = load_font(args.colorbar_font_size)
    tiles = [im for _, rows in cases for _, row in rows for im in row]
    tile_height = max(im.height for im in tiles)
    tile_width = max(max(im.width for im in tiles),
                     math.ceil(max(header_font.getlength(title) for title, _ in COLUMNS)))
    bounds = [row_crop_bounds(rows, tile_height, args.row_padding) for _, rows in cases]
    row_height = max(bottom - top for top, bottom in bounds)
    block_height = 2 * row_height + args.line_space
    image_height = len(cases) * block_height + (len(cases) - 1) * args.block_space

    # Derive both label columns from the actual font metrics.
    group_w = math.ceil(max(block_font.getlength(name) for name, _ in cases))
    view_w = math.ceil(max(view_font.getlength(view) for _, rows in cases for view, _ in rows))
    group_right = args.gap + group_w
    if args.label_gap is None:
        # Preserve the original font-based spacing and pixel rounding.
        separator_x = group_right + args.view_font_size // 2
        view_x = separator_x + (args.view_font_size + view_w) // 2
    else:
        separator_x = group_right + args.label_gap // 2
        view_x = group_right + args.label_gap + view_w // 2
    left = view_x + view_w // 2 + args.left_label_gap
    stride = tile_width + args.column_gap
    centers = [left + tile_width // 2 + i * stride for i in range(len(COLUMNS))]
    right = left + (len(COLUMNS) - 1) * stride + tile_width

    # Align all header baselines, including the descenders in “stage”.
    boxes = [header_font.getbbox(title, anchor="ms") for title, _ in COLUMNS]
    baseline = args.gap - min(box[1] for box in boxes)
    header_bottom = baseline + max(box[3] for box in boxes)
    top = header_bottom + args.header_gap

    vmin, vmax = args.clim
    ticks = [f"{vmin + (vmax - vmin) * i / 4:.4g}" for i in range(5)]
    tick_w = math.ceil(max(bar_font.getlength(t) for t in ticks))
    bar_length = args.colorbar_length or round(image_height * .75)
    if bar_length > image_height:
        raise ValueError("colorbar length exceeds the height of the image rows")
    unit_offset = round(bar_font.size * 1.32)
    if args.colorbar_position is None:
        bar_x = right + args.colorbar_gap
        bar_y = top + (image_height - bar_length + unit_offset) // 2
    else:
        bar_x, bar_y = args.colorbar_position
    unit_y = bar_y - unit_offset
    if unit_y < bar_font.size // 2:
        unit_y = bar_y + bar_length + unit_offset
    tick_length = max(2, round(bar_font.size * .28))
    width = max(right, bar_x + args.colorbar_thickness + 2 * tick_length + tick_w)
    height = max(top + image_height, bar_y + bar_length + bar_font.size // 2, unit_y + bar_font.size)
    canvas = Image.new("RGB", (width + args.gap, height + args.gap), args.background)
    draw = ImageDraw.Draw(canvas)

    # Short, aligned underlines leave space between the three methods.
    inset = round(tile_width * .02)
    line_width = max(1, round(args.font_size * .03))
    header_y = header_bottom + args.header_gap // 2
    for cx, (title, _) in zip(centers, COLUMNS):
        draw.text((cx, baseline), title, font=header_font, fill="black", anchor="ms")
        if args.header_gap:
            half = tile_width // 2 - inset
            draw.line((cx - half, header_y, cx + half, header_y), fill=HEADER_RULE, width=line_width + 1)

    for i, ((name, rows), (crop_top, crop_bottom)) in enumerate(zip(cases, bounds)):
        block_y = top + i * (block_height + args.block_space)
        if i:
            middle = block_y - args.block_space // 2
            draw.line((left + inset, middle, right - inset, middle), fill=CASE_RULE, width=line_width)
        draw.text((args.gap + group_w // 2, block_y + block_height // 2),
                  name, font=block_font, fill="black", anchor="mm")
        end_gap = row_height // 3
        draw.line((separator_x, block_y + end_gap, separator_x, block_y + block_height - end_gap),
                  fill=LABEL_RULE, width=line_width)
        for j, (view, row) in enumerate(rows):
            row_y = block_y + j * (row_height + args.line_space)
            draw.text((view_x, row_y + row_height // 2), view, font=view_font, fill="black", anchor="mm")
            # Paste the native pixels. Only the empty white margins are trimmed.
            padded_y = row_y + (row_height - (crop_bottom - crop_top)) // 2
            for cx, tile in zip(centers, row):
                offset = (tile_height - tile.height) // 2
                y0, y1 = max(0, crop_top - offset), min(tile.height, crop_bottom - offset)
                if y0 < y1:
                    canvas.paste(tile.crop((0, y0, tile.width, y1)),
                                 (cx - tile.width // 2, padded_y + offset + y0 - crop_top))

    draw_colorbar(draw, bar_x, bar_y, bar_length, args.colorbar_thickness, ticks, bar_font, tick_length, unit_y)
    return canvas


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument("folder", nargs="?", type=Path, default=SCRIPT_DIR, help="parent folder of cases")
    parser.add_argument("--folders", nargs="+", help="case folder names in display order")
    parser.add_argument("-o", "--output", type=Path, default=Path("merged_heatmaps.png"),
                        help="output filename relative to the script directory or an absolute path")
    parser.add_argument("--gap", type=int, default=24, help="outer margin in pixels")
    parser.add_argument("--column-gap", "--column_gap", type=int, default=94, help="column gap in pixels")
    parser.add_argument("--line-space", "--line_space", type=int, default=0, help="extra gap between views")
    parser.add_argument("--row-padding", type=int, default=60, help="white margin above and below each view")
    parser.add_argument("--block-space", "--block_space", type=int, default=90, help="gap between cases")
    parser.add_argument("--font-size", type=int, default=105, help="column title size in pixels")
    parser.add_argument("--header-gap", "--header_gap", type=int, default=86, help="gap below column labels")
    parser.add_argument("--label-gap", "--label_gap", type=int, metavar="PX",
                        help="gap between the tooth type and view columns in pixels (auto if omitted)")
    parser.add_argument("--left-label-gap", "--left_label_gap", type=int, default=110, help="gap after view labels")
    parser.add_argument("--block-font-size", "--block_font_size", type=int, default=105, help="case label size")
    parser.add_argument("--view-font-size", type=int, default=105, help="view label size")
    parser.add_argument("--block-bold", "--block_bold", action=argparse.BooleanOptionalAction, default=True,
                        help="bold case labels")
    parser.add_argument("--background", default="white")
    parser.add_argument("--clim", nargs="+", type=float, default=[0.0, 0.2], help="MAX or MIN MAX in mm")
    parser.add_argument("--colorbar-font-size", type=int, default=96, help="tick label size")
    parser.add_argument("--colorbar-length", "--colorbar-width", "--colorbar_width", type=int,
                        help="vertical colorbar length in pixels (auto: 75 percent of image rows)")
    parser.add_argument("--colorbar-thickness", type=int, default=78, help="bar thickness in pixels")
    parser.add_argument("--colorbar-gap", type=int, default=86, help="space between image columns and bar")
    parser.add_argument("--colorbar-position", "--colorbar_position", nargs=2, type=int, metavar=("X", "Y"),
                        help="override automatic placement with the top-left pixel coordinates")
    args = parser.parse_args()
    if len(args.clim) == 1:
        args.clim.insert(0, 0.0)
    if len(args.clim) != 2 or not all(map(math.isfinite, args.clim)) or args.clim[0] >= args.clim[1]:
        parser.error("--clim expects a positive MAX or finite MIN MAX with MIN < MAX")
    if args.label_gap is not None and args.label_gap < 0:
        parser.error("--label-gap must be nonnegative")
    if min(args.gap, args.column_gap, args.line_space, args.row_padding, args.block_space,
           args.header_gap, args.left_label_gap, args.colorbar_gap, *(args.colorbar_position or [])) < 0:
        parser.error("gaps, padding and coordinates must be nonnegative")
    if min(args.font_size, args.block_font_size, args.view_font_size,
           args.colorbar_font_size, args.colorbar_thickness) < 1:
        parser.error("font sizes and colorbar thickness must be positive")
    if args.colorbar_length is not None and args.colorbar_length < 2:
        parser.error("colorbar length must be at least 2 pixels")
    try:
        cases = load_cases(args.folder.expanduser().resolve(), args.folders)
        canvas = compose(cases, args)
    except ValueError as exc:
        parser.error(str(exc))
    output = args.output.expanduser()
    if not output.is_absolute():
        output = SCRIPT_DIR / output
    output.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output)
    print(f"saved {output.resolve()} ({canvas.width} x {canvas.height}, {len(cases)} cases)")


if __name__ == "__main__":
    main()
