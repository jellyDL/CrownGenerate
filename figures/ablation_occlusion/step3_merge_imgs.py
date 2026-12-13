#!/usr/bin/env python3
"""Merge Fig. 7 occlusion maps. The default pairs each full view with a detail.

    python step3_merge_imgs.py
    python step3_merge_imgs.py --detail-zoom 2.0 -o preview.png

Use --layout cases or --layout methods for the two previous layouts.
"""
from __future__ import annotations

import argparse
import math
from itertools import groupby
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps
from occlusion_colormap_shining3d import PENETRATION_COLOR, occlusion_colormap

SCRIPT_DIR = Path(__file__).resolve().parent
ROW_FILES = ("gt_heatmap.png", "ablation_heatmap.png", "our_heatmap.png")
TOOTH_TYPES = ("Incisor", "Incisor", "Canine", "Premolar", "Premolar", "Molar", "Molar", "Molar")

# 原始 900 × 560 图像上以左上角为原点的放大中心 (x, y)。
# 每个病例的三种方法共用一个中心，改变行顺序时仍按目录名匹配。
DETAIL_CENTERS = {
    "00004f28-f49f-58f8-8ef8-8504fdcbca6f": (331, 213),
    "00846fbb-7b3f-557a-ba1e-cc10747383de": (442, 251),
    "02b425f7-d65e-5813-ad69-11837a2977bf": (318, 321),
    "058268c5-dc9c-50b0-9c49-e2fb867dd41e": (410, 270),
}


def load_font(size: int, bold: bool = False):
    names = ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", "DejaVuSans-Bold.ttf") if bold else ("/System/Library/Fonts/Supplemental/Arial.ttf", "DejaVuSans.ttf")
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def tooth_fdi(case_dir: Path) -> str:
    margins = list(case_dir.glob("*-margin.xyz"))
    if len(margins) != 1:
        raise ValueError(f"expected exactly one FDI margin file in {case_dir}")
    fdi = margins[0].stem.removesuffix("-margin")
    if len(fdi) != 2 or fdi[0] not in "1234" or fdi[1] not in "12345678":
        raise ValueError(f"invalid permanent tooth FDI number in {margins[0]}")
    return fdi


def detail_boxes(names, size, args):
    """Calculate one source box per case, shared by the markers and the three insets."""
    width, height = size
    centers = dict(DETAIL_CENTERS)
    for case, x, y in args.detail_center:
        if case not in names:
            raise ValueError(f"--detail-center: case not in the selected rows: {case}")
        centers[case] = (float(x), float(y))
    radius = args.detail_size / (2 * args.detail_zoom)
    boxes = []
    for name in names:
        if name not in centers:
            raise ValueError(f"no detail center for {name}; specify --detail-center {name} X Y")
        x, y = centers[name]
        box = (x - radius, y - radius, x + radius, y + radius)
        if not (0 <= box[0] < box[2] <= width and 0 <= box[1] < box[3] <= height):
            raise ValueError(f"detail for {name} at ({x}, {y}) is outside {width} x {height}; "
                             "adjust --detail-center, --detail-zoom or --detail-size")
        boxes.append(box)
    return boxes


def draw_pair(canvas, draw, panel, x, y, box, args):
    """Paste the full image 1:1. Sample the inset before marking its location."""
    side = args.detail_size
    inset_x = x + panel.width + args.detail_gap
    inset_y = y + (panel.height - side) // 2
    canvas.paste(panel, (x, y))
    inset = panel.resize((side, side), Image.Resampling.BILINEAR, box=box)
    canvas.paste(inset, (inset_x, inset_y))
    draw.rectangle((inset_x, inset_y, inset_x + side - 1, inset_y + side - 1),
                   outline="#8F8F8F", width=4)
    # Keep the four corners open, with a white keyline against the wireframe.
    left, top, right, bottom = (round(v) for v in box)
    arm = min(42, (right - left) // 3)
    stroke = args.corner_width
    halo = max(1, stroke // 2)
    layers = ((stroke + 2 * halo, arm + halo, "white"), (stroke, arm, "#15202A"))
    for px, sx in ((x + left, 1), (x + right, -1)):
        for py, sy in ((y + top, 1), (y + bottom, -1)):
            for width, length, color in layers:
                half = width // 2
                draw.line((px - sx * half, py, px + sx * length, py), fill=color, width=width)
                draw.line((px, py - sy * half, px, py + sy * length), fill=color, width=width)


def detail_columns(rows, fdis, names, args):
    """Fig. 7: method columns, tooth-type groups, no printed FDI numbers."""
    width, height = rows[0][0].size
    if any(im.size != (width, height) for row in rows for im in row):
        raise ValueError("all overview panels must have the same dimensions for aligned details")
    if args.detail_size > height:
        raise ValueError(f"--detail-size cannot exceed the overview height ({height} px)")
    boxes = detail_boxes(names, (width, height), args)
    font = load_font(args.font_size, bold=True)
    kinds = [TOOTH_TYPES[int(fdi[-1]) - 1] for fdi in fdis] if args.tooth_groups else [""] * len(rows)
    label_width = math.ceil(max(font.getlength(kind) for kind in kinds))
    left = args.gap + (label_width + args.label_gap if args.tooth_groups else 0)
    pair_width = width + args.detail_gap + args.detail_size
    # The camera leaves a white strip at the left of the full view. Centre
    # the headings over the visible content without cropping the image.
    inset = width // 10
    column_width = max(pair_width - inset, math.ceil(max(font.getlength(s) for s in args.labels)))
    stride = column_width + inset + args.column_gap
    xs = [left + i * stride for i in range(len(args.labels))]
    right = xs[-1] + inset + column_width
    titles = [font.getbbox(s, anchor="ms") for s in args.labels]
    baseline = args.gap - min(b[1] for b in titles)
    header_bottom = baseline + max(b[3] for b in titles)
    top = header_bottom + args.header_gap
    ys = [top]
    for previous, current in zip(kinds, kinds[1:]):
        extra = args.group_gap if previous != current else 0
        ys.append(ys[-1] + height + args.row_gap + extra)
    grid = Image.new("RGB", (right, ys[-1] + height), args.background)
    draw = ImageDraw.Draw(grid)
    rule_y = header_bottom + round(.4 * args.header_gap)
    for x, title in zip(xs, args.labels):
        draw.text((x + inset + column_width // 2, baseline), title, font=font, fill="black", anchor="ms")
        if args.header_gap:
            draw.line((x + inset, rule_y, x + inset + column_width - 1, rule_y), fill="#A5ACB2", width=4)
    if args.tooth_groups:
        start = 0
        sep_x = left - min(14, args.label_gap // 2)
        for kind, group in groupby(kinds):
            stop = start + len(list(group))
            y0, y1 = ys[start], ys[stop - 1] + height
            if start:
                mid = (ys[start - 1] + height + y0) // 2
                draw.line((left + inset, mid, right - 1, mid), fill="#C6CDD2", width=3)
            draw.text((args.gap + label_width // 2, (y0 + y1) // 2), kind, font=font, anchor="mm", fill="black")
            draw.line((sep_x, y0 + height // 3, sep_x, y1 - height // 3), fill="#BDC4CA", width=3)
            start = stop
    padding = (column_width + inset - pair_width) // 2
    for y, row, box in zip(ys, rows, boxes):
        for x, panel in zip(xs, row):
            draw_pair(grid, draw, panel, x + padding, y, box, args)
    return grid, top


def case_columns(rows, fdis, args):
    """Place one case per column, keeping its three original panels vertically aligned."""
    font = load_font(args.font_size)
    bold = load_font(args.font_size, bold=True)
    labels = ["Reference\ncrown" if s == "Reference Crown" else s for s in args.labels]
    label_width = math.ceil(max(font.getlength(line) for s in labels for line in s.splitlines()))
    tile_w = max(im.width for row in rows for im in row)
    tile_h = max(im.height for row in rows for im in row)
    # Match Fig. 8: a short grey rule under each tooth-type heading.
    kinds = [TOOTH_TYPES[int(fdi[-1]) - 1] for fdi in fdis]
    label_x = args.gap + label_width // 2
    x = args.gap + label_width + args.label_gap
    xs = []
    for i, kind in enumerate(kinds):
        if i and args.tooth_groups and kinds[i - 1] != kind:
            x += args.group_gap
        xs.append(x)
        x += tile_w + args.column_gap
    right = xs[-1] + tile_w
    group_y = args.gap + args.font_size // 2
    rule_y = group_y + round(.85 * args.font_size)
    fdi_y = rule_y + round(.85 * args.font_size) if args.tooth_groups else group_y
    top = fdi_y + args.font_size // 2 + args.header_gap
    ys = [top + i * (tile_h + args.row_gap) for i in range(len(labels))]
    bottom = ys[-1] + tile_h
    grid = Image.new("RGB", (right, bottom), args.background)
    draw = ImageDraw.Draw(grid)
    if args.tooth_groups:
        start = 0
        for kind, group in groupby(kinds):
            stop = start + len(list(group))
            x0, x1 = xs[start], xs[stop - 1] + tile_w
            draw.text(((x0 + x1) // 2, group_y), kind, font=bold, anchor="mm", fill="black")
            draw.line((x0, rule_y, x1 - 1, rule_y), fill="#A5ACB2", width=max(1, round(args.font_size * .04)))
            start = stop
    for y, label in zip(ys, labels):
        draw.multiline_text((label_x, y + tile_h // 2), label, font=font, align="center",
                            anchor="mm", spacing=args.font_size // 10, fill="black")
    for x, fdi, panels in zip(xs, fdis, rows):
        draw.text((x + tile_w // 2, fdi_y), f"FDI {fdi}", font=font, anchor="mm", fill="black")
        for y, panel in zip(ys, panels):
            grid.paste(panel, (x + (tile_w - panel.width) // 2, y + (tile_h - panel.height) // 2))
    return grid, top


def method_columns(rows, fdis, args):
    """Legacy layout with the three methods in columns."""
    row_tooth_types = [TOOTH_TYPES[int(fdi[-1]) - 1] for fdi in fdis] if args.tooth_groups else []
    tile_width = max(image.width for row in rows for image in row)
    tile_height = max(image.height for row in rows for image in row)
    font = load_font(args.font_size)
    header_boxes = [font.getbbox(label, anchor="lt") for label in args.labels]
    header_text_height = max(box[3] for box in header_boxes)
    header_height = header_text_height + args.header_gap
    row_stride = tile_height + args.row_gap
    image_top = args.gap + header_height
    row_positions = [image_top + index * row_stride for index in range(len(rows))]
    group_labels = []
    row_index = 0
    for group_index, (label, group) in enumerate(groupby(row_tooth_types)):
        first = row_index
        row_index += len(list(group))
        for index in range(first, row_index):
            row_positions[index] += group_index * args.row_gap
        group_center_y = (row_positions[first] + row_positions[row_index - 1] + tile_height) // 2
        group_labels.append((label, group_center_y))
    image_bottom = row_positions[-1] + tile_height
    column_stride = tile_width + args.column_gap
    label_width = math.ceil(max((font.getlength(label) for label, _ in group_labels), default=0))
    image_left = args.gap
    if group_labels:
        image_left += label_width + args.font_size
    image_right = image_left + 2 * column_stride + tile_width
    canvas = Image.new("RGB", (image_right, image_bottom), args.background)
    draw = ImageDraw.Draw(canvas)
    for column, label in enumerate(args.labels):
        x = image_left + column * column_stride + tile_width // 2
        label_height = header_boxes[column][3]
        draw.text((x, args.gap + header_text_height - label_height), label, font=font, fill="black", anchor="mt")
    for label, center_y in group_labels:
        draw.text((args.gap + label_width // 2, center_y), label, font=font, fill="black", anchor="mm")
    for y, row in zip(row_positions, rows):
        for column, image in enumerate(row):
            x = image_left + column * column_stride
            tile = ImageOps.contain(image, (tile_width, tile_height))
            canvas.paste(tile, (x + (tile_width - tile.width) // 2, y + (tile_height - tile.height) // 2))
    return canvas, image_top


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", nargs="?", type=Path, default=SCRIPT_DIR)
    parser.add_argument("--layout", choices=("detail", "cases", "methods"), default="detail",
                        help="full views with insets (default), case columns, or plain method columns")
    parser.add_argument("--detail-zoom", "--zoom", type=float, default=2.2,
                        help="magnification relative to the full view (default: 2.2)")
    parser.add_argument("--detail-size", type=int, default=340, help="inset side in pixels (default: 340)")
    parser.add_argument("--detail-gap", type=int, default=50, help="gap between overview and inset (default: 50)")
    parser.add_argument("--corner-width", type=int, default=9, metavar="PX",
                        help="corner stroke width in pixels, excluding the white outline (default: %(default)s)")
    parser.add_argument("--detail-center", nargs=3, action="append", default=[], metavar=("CASE", "X", "Y"),
                        help="case folder name and center in source pixels from top left (repeat per case)")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--cases", nargs="+", metavar="DIR", help="case folders in display order, relative to folder or absolute")
    selection.add_argument("--list", dest="case_list", type=Path, help="file listing case folders in display order")
    parser.add_argument("-o", "--output", type=Path, default=Path("merged_heatmaps.png"))
    # Pixel defaults for the new layout and the two earlier layouts, respectively.
    dimensions = (
        ("gap", 25, 30, "outer margin"),
        ("label-gap", 159, 85, "gap after the left labels"),
        ("group-gap", 93, 120, "extra space between tooth groups"),
        ("column-gap", 78, 56, "space between columns"),
        ("row-gap", 52, 94, "space between rows"),
        ("header-gap", 114, 58, "space below column headings"),
        ("colorbar-font-size", 99, 96, "tick label size"),
        ("colorbar-unit-gap", 88, 30, "gap between (mm) and the negative swatch"),
        ("colorbar-thickness", 72, 76, "colorbar thickness"),
        ("colorbar-gap", 153, 90, "space before the colorbar"),
    )
    for name, current, legacy, description in dimensions:
        parser.add_argument("--" + name, type=int, metavar="PX",
                            help=f"{description} (detail: {current}, cases/methods: {legacy})")
    parser.add_argument("--font-size", type=int, default=108, help="column label font size")
    parser.add_argument("--labels", nargs=3, metavar=("GT", "WITHOUT", "WITH"))
    parser.add_argument("--tooth-groups", action=argparse.BooleanOptionalAction, default=None,
                        help="label consecutive cases by tooth type and add space between groups")
    parser.add_argument("--background", default="white")
    parser.add_argument("--clim", nargs="+", type=float, default=[0, 0.6], help="clearance limits in mm: MAX or 0 MAX (Fig. 7: 0 0.6); match step2")
    parser.add_argument("--colorbar-length", type=int, help="length of the clearance scale in pixels")
    parser.add_argument("--colorbar-position", nargs=2, type=int,
                        metavar=("X", "Y"), help="colorbar top-left position in pixels")
    args = parser.parse_args()
    detail = args.layout == "detail"
    by_case = args.layout == "cases"
    for name, current, legacy, _ in dimensions:
        attr = name.replace("-", "_")
        if getattr(args, attr) is None:
            setattr(args, attr, current if detail else legacy)
    if args.labels is None:
        args.labels = ("Reference crown" if detail else "Reference Crown", "I-Opposing", "Full model")
    if args.tooth_groups is None:
        args.tooth_groups = detail or by_case
    if not math.isfinite(args.detail_zoom) or args.detail_zoom <= 0:
        parser.error("--detail-zoom must be finite and positive")
    if args.detail_size <= 0 or args.detail_gap < 0:
        parser.error("--detail-size must be positive and --detail-gap nonnegative")
    if args.corner_width <= 0:
        parser.error("--corner-width must be positive")
    if min(args.label_gap, args.group_gap) < 0:
        parser.error("label and group gaps must be nonnegative")
    if len(args.clim) not in (1, 2): parser.error("--clim expects MAX or MIN MAX")
    vmin, vmax = (0.0, args.clim[0]) if len(args.clim) == 1 else args.clim
    if not all(math.isfinite(v) for v in (vmin, vmax)) or vmin != 0 or vmax <= 0: parser.error("--clim requires MIN=0 and finite MAX>0; negative distances use the penetration color")
    if min(args.gap, args.row_gap, args.column_gap, args.header_gap, args.colorbar_gap, args.colorbar_unit_gap) < 0 or args.font_size <= 0: parser.error("gaps must be nonnegative and font-size must be positive")
    if args.colorbar_thickness <= 0 or args.colorbar_font_size <= 0: parser.error("colorbar dimensions and font size must be positive")
    root = args.folder.expanduser().resolve()
    if root.is_file():
        if args.case_list or args.cases:
            parser.error("a positional list file cannot be combined with --list or --cases")
        args.case_list = root
        root = SCRIPT_DIR
    if not root.is_dir(): parser.error(f"folder does not exist: {root}")
    entries = args.cases
    if args.case_list:
        try:
            entries = [line.strip() for line in args.case_list.expanduser().read_text(encoding="utf-8-sig").splitlines()
                       if line.strip() and not line.lstrip().startswith("#")]
        except (OSError, UnicodeError) as exc:
            parser.error(f"cannot read case list: {exc}")
    if entries is not None:
        sample_dirs = [Path(entry).expanduser() for entry in entries]
        sample_dirs = [p if p.is_absolute() else root / p for p in sample_dirs]
    else:
        sample_dirs = sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".") and p.name != "__pycache__")
    rows = []
    fdis = []
    names = []
    for sample_dir in sample_dirs:
        paths = tuple(sample_dir / name for name in ROW_FILES)
        missing = [p.name for p in paths if not p.is_file()]
        if missing:
            if entries is not None or ((detail or by_case) and any(sample_dir.glob("*-margin.xyz"))):
                parser.error(f"missing panels in {sample_dir.name}: {', '.join(missing)}. Run step2_render_heatmap.py first.")
            print(f"skip {sample_dir.name}/{', '.join(missing)} (missing)"); continue
        if by_case or args.tooth_groups:
            try:
                fdis.append(tooth_fdi(sample_dir))
            except ValueError as exc:
                parser.error(str(exc))
        with_images = []
        for path in paths:
            with Image.open(path) as image: with_images.append(image.convert("RGB"))
        rows.append(with_images)
        names.append(sample_dir.name)
        print(f"case {len(rows)}: {sample_dir.name}")
    if not rows: parser.error(f"no complete image rows found in {root}")
    if detail:
        try:
            grid, image_top = detail_columns(rows, fdis, names, args)
        except ValueError as exc:
            parser.error(str(exc))
    else:
        layout = case_columns if by_case else method_columns
        grid, image_top = layout(rows, fdis, args)
    image_right, image_bottom = grid.size
    image_height = image_bottom - image_top
    bar_length = args.colorbar_length
    if detail and bar_length is None:
        bar_length = min(1136, max(4 * args.colorbar_font_size, round(image_height * .56)))
    elif bar_length is None:
        bar_length = min(1320 if by_case else 900, max(2, round(image_height * .76)))
    if not 2 <= bar_length <= image_height: parser.error(f"colorbar-length must be between 2 and image region height ({image_height} pixels)")
    if detail:
        # Match the lower-right legend in Fig. 8, allowing room above for the swatch.
        min_top = args.gap + round(2.85 * args.colorbar_font_size) + args.colorbar_unit_gap
        auto_y = max(min_top, image_bottom - bar_length - round(1.28 * args.colorbar_font_size))
    else:
        legend_offset = round(1.2 * args.colorbar_font_size) + args.colorbar_unit_gap // 2
        auto_y = image_top + (image_height - bar_length) // 2 + legend_offset
    default_bar_position = (image_right + args.colorbar_gap, auto_y)
    bar_x, bar_y = args.colorbar_position or default_bar_position
    if min(bar_x, bar_y) < 0: parser.error("colorbar-position coordinates must be nonnegative")
    colorbar_font = load_font(args.colorbar_font_size)
    tick_count = 5
    tick_labels = [f"{vmin + (vmax - vmin) * i / (tick_count - 1):.4g}" for i in range(tick_count)]
    tick_width = max(colorbar_font.getlength(x) for x in tick_labels + ["<0"])
    penetration_height = max(12, args.colorbar_font_size)
    # The negative-distance category is discrete. Leave space between it and zero.
    cap_bottom = bar_y - round(.85 * penetration_height)
    cap_top = cap_bottom - penetration_height
    unit_bottom = cap_top - args.colorbar_unit_gap
    tick_len = max(2, round(args.colorbar_font_size * .28) if detail else args.colorbar_font_size // 4)
    tick_x = bar_x + args.colorbar_thickness + 2 * tick_len
    unit_box = colorbar_font.getbbox("(mm)", anchor="lb")
    if unit_bottom + unit_box[1] < 0: parser.error("colorbar unit would extend above canvas; increase colorbar-position Y or reduce colorbar-unit-gap")
    unit_x = bar_x + (args.colorbar_thickness + 2 * tick_len + math.ceil(tick_width)) // 2
    canvas_width = max(image_right, tick_x + math.ceil(tick_width), unit_x + unit_box[2] // 2) + args.gap
    bottom_gap = max(args.gap, 52) if detail else args.gap
    canvas_height = max(image_bottom + bottom_gap, bar_y + bar_length + args.colorbar_font_size + args.gap)
    canvas = Image.new("RGB", (canvas_width, canvas_height), args.background)
    draw = ImageDraw.Draw(canvas)
    canvas.paste(grid, (0, 0))
    draw.text((unit_x, unit_bottom), "(mm)", font=colorbar_font, fill="black", anchor="mb")
    # Negative distance is blue-violet. Clearance runs from red at zero
    # through yellow to green, using the exact same lookup table as step2.
    cmap = occlusion_colormap()
    draw.rectangle((bar_x, cap_top, bar_x + args.colorbar_thickness - 1, cap_bottom - 1),
                   fill=PENETRATION_COLOR, outline=None if detail else "black")
    draw.text((tick_x, (cap_top + cap_bottom) // 2), "<0", font=colorbar_font, fill="black", anchor="lm")
    for index in range(bar_length):
        color = tuple(round(c * 255) for c in cmap(index / (bar_length - 1))[:3])
        draw.line((bar_x, bar_y + index, bar_x + args.colorbar_thickness - 1, bar_y + index), fill=color)
    if not detail:
        draw.rectangle((bar_x, bar_y, bar_x + args.colorbar_thickness - 1, bar_y + bar_length - 1), outline="black")
    for i, label in enumerate(tick_labels):
        tick_y = bar_y + round((bar_length - 1) * i / (tick_count - 1))
        draw.line((bar_x + args.colorbar_thickness, tick_y, bar_x + args.colorbar_thickness + tick_len, tick_y),
                  fill="black", width=max(1, args.colorbar_font_size // 28))
        draw.text((tick_x, tick_y), label, font=colorbar_font, fill="black", anchor="lm")
    output = args.output.expanduser()
    if not output.is_absolute():
        output = SCRIPT_DIR / output
    output.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output)
    print(f"saved {output.resolve()} ({canvas.width} x {canvas.height}, {len(rows)} cases)")


if __name__ == "__main__":
    main()
