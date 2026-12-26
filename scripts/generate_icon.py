"""Programmatic multi-resolution Windows .ico generator for Personal Offline Accounting.

Generates a Deep Obsidian-Emerald (#0B120F) & Burnished Brass (#D4AF37) / Emerald (#10B981)
balanced double-entry scale & ledger-vault badge icon at 16x16, 32x32, 48x48, and 256x256.
"""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw

OBSIDIAN = (11, 18, 15, 255)        # #0B120F
SURFACE = (19, 30, 25, 255)         # #131E19
BORDER = (35, 53, 45, 255)          # #23352D
BRASS = (212, 175, 55, 255)         # #D4AF37
BRASS_LIGHT = (242, 214, 117, 255)  # #F2D675
EMERALD = (16, 185, 129, 255)       # #10B981
IVORY = (245, 245, 240, 255)        # #F5F5F0

ICON_SIZES = [(16, 16), (32, 32), (48, 48), (256, 256)]


def render_icon_master(size: int = 512) -> Image.Image:
    """Render a high-resolution master icon for crisp downsampling."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = int(size * 0.05)
    radius = int(size * 0.20)

    # Outer vault badge (Deep Obsidian-Emerald rounded square with Burnished Brass rim)
    draw.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=radius,
        fill=OBSIDIAN,
        outline=BRASS,
        width=max(4, int(size * 0.032)),
    )

    # Inner elevated ledger vault recess
    inner_pad = int(size * 0.12)
    draw.rounded_rectangle(
        [inner_pad, inner_pad, size - inner_pad, size - inner_pad],
        radius=int(radius * 0.72),
        fill=SURFACE,
        outline=BORDER,
        width=max(2, int(size * 0.015)),
    )

    cx = size // 2

    # Subtle emerald vault shield ring behind the scale
    ring_r = int(size * 0.27)
    ring_cy = int(size * 0.50)
    draw.ellipse(
        [cx - ring_r, ring_cy - ring_r, cx + ring_r, ring_cy + ring_r],
        outline=EMERALD,
        width=max(3, int(size * 0.022)),
    )

    # Balance scale central pillar (Burnished Brass)
    pillar_w = int(size * 0.038)
    pillar_top = int(size * 0.24)
    pillar_bot = int(size * 0.74)
    draw.rounded_rectangle(
        [cx - pillar_w // 2, pillar_top, cx + pillar_w // 2, pillar_bot],
        radius=max(2, pillar_w // 2),
        fill=BRASS,
    )

    # Top finial diamond / pivot
    pivot_r = int(size * 0.045)
    pivot_y = int(size * 0.28)
    draw.ellipse(
        [cx - pivot_r, pivot_y - pivot_r, cx + pivot_r, pivot_y + pivot_r],
        fill=BRASS_LIGHT,
        outline=OBSIDIAN,
        width=max(2, int(size * 0.01)),
    )

    # Horizontal balance beam (perfectly level = Debits == Credits)
    beam_half = int(size * 0.25)
    beam_h = int(size * 0.030)
    draw.rounded_rectangle(
        [cx - beam_half, pivot_y - beam_h // 2, cx + beam_half, pivot_y + beam_h // 2],
        radius=max(2, beam_h // 2),
        fill=BRASS,
    )

    # Left & Right scale chains + pans (Emerald & Ivory ledger pans)
    pan_y = int(size * 0.54)
    pan_rx = int(size * 0.115)
    pan_ry = int(size * 0.048)
    chain_w = max(2, int(size * 0.014))

    for side in (-1, 1):
        px = cx + side * int(size * 0.22)
        # V-shaped suspension cords
        draw.line([(px, pivot_y + beam_h // 2), (px - pan_rx + 8, pan_y)], fill=BRASS_LIGHT, width=chain_w)
        draw.line([(px, pivot_y + beam_h // 2), (px + pan_rx - 8, pan_y)], fill=BRASS_LIGHT, width=chain_w)

        # Pan bowl (chord / semicircle)
        draw.chord(
            [px - pan_rx, pan_y - pan_ry, px + pan_rx, pan_y + pan_ry * 2],
            start=0,
            end=180,
            fill=EMERALD if side == -1 else BRASS,
            outline=IVORY,
            width=max(2, int(size * 0.01)),
        )

    # Pedestal base (vault foundation)
    base_w = int(size * 0.24)
    base_h = int(size * 0.052)
    base_y = int(size * 0.72)
    draw.rounded_rectangle(
        [cx - base_w // 2, base_y, cx + base_w // 2, base_y + base_h],
        radius=max(3, base_h // 2),
        fill=BRASS,
    )

    # Emerald accent bar at very bottom representing balanced ledger line
    bar_w = int(size * 0.34)
    bar_h = int(size * 0.024)
    bar_y = int(size * 0.805)
    draw.rounded_rectangle(
        [cx - bar_w // 2, bar_y, cx + bar_w // 2, bar_y + bar_h],
        radius=max(2, bar_h // 2),
        fill=EMERALD,
    )

    return img


def generate_icon(output_path: Path | None = None) -> Path:
    """Generate assets/app_icon.ico with embedded multi-resolution frames."""
    project_root = Path(__file__).resolve().parent.parent
    target = output_path or (project_root / "assets" / "app_icon.ico")
    target.parent.mkdir(parents=True, exist_ok=True)

    master = render_icon_master(512)
    master.save(target, format="ICO", sizes=ICON_SIZES)
    return target


if __name__ == "__main__":
    out = generate_icon()
    print(f"Generated icon: {out} ({out.stat().st_size} bytes)")
