"""Deterministic multi-size origami-bird brand icon generator for JianVox.

Uses only Pillow (already a pinned dependency). Generates:
- assets/app.svg  (true geometric vector SVG)
- assets/app.png  (256x256 antialiased transparent PNG)
- assets/app.ico  (size-optimized 16, 24, 32, 48, 64, 128, 256 px icons)
"""
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent / "assets"

# Brand palette (harmonized with hero illustration)
BG_TEAL = "#2F7D75"
INK = "#1E3F39"
PAPER = "#F7F0DF"
PAPER_SHADE = "#EAD9B7"
SAGE = "#A8DA7C"
SAGE_DARK = "#62B372"
AMBER = "#F2BF38"
AMBER_DARK = "#C87D18"
BLUSH = "#F2B082"


def _render_size(size: int) -> Image.Image:
    """Render a size-optimized brand icon at 4x supersampling, then LANCZOS downsample."""
    ss = 4
    w = size * ss
    im = Image.new("RGBA", (w, w), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    def pt(x, y):
        return (x * w / 256.0, y * w / 256.0)

    def pts(coords):
        return [pt(x, y) for x, y in coords]

    def sc(v):
        return max(1, int(round(v * w / 256.0)))

    # 1. Rounded square background badge (true transparent corners)
    pad = 8 if size >= 32 else 4
    rad = 56 if size >= 32 else 60
    d.rounded_rectangle(
        [pt(pad, pad), pt(256 - pad, 256 - pad)],
        radius=sc(rad),
        fill=BG_TEAL,
    )

    # Stroke width scales up at small sizes for crisp legibility
    if size >= 64:
        sw = sc(9)
    elif size >= 32:
        sw = sc(12)
    else:
        sw = sc(15)

    # Small-size mode (16 / 24 px): zoomed-in bold bird + headphones + beak
    if size <= 24:
        # Headband arc (thick sage arc)
        d.arc([pt(52, 24), pt(186, 158)], start=195, end=345, fill=INK, width=sc(34))
        d.arc([pt(56, 28), pt(182, 154)], start=200, end=340, fill=SAGE, width=sc(18))

        # Origami bird body + wing (enlarged, high-contrast paper white)
        body = pts([(26, 98), (94, 118), (118, 66), (176, 72), (196, 126), (168, 192), (76, 212), (96, 166), (48, 148)])
        d.polygon(body, fill=PAPER, outline=INK, width=sw)

        # Open amber beak (large & unmistakable)
        beak = pts([(184, 102), (242, 92), (218, 128), (240, 154), (184, 146)])
        d.polygon(beak, fill=AMBER, outline=INK, width=sc(10))

        # Bold headphones earcup
        d.ellipse([pt(58, 92), pt(132, 166)], fill=SAGE, outline=INK, width=sw)
        d.ellipse([pt(76, 110), pt(114, 148)], fill=SAGE_DARK)

        # Crisp eye dot
        d.ellipse([pt(144, 104), pt(168, 128)], fill=INK)

        return im.resize((size, size), Image.Resampling.LANCZOS)

    # Medium-size mode (32 / 48 px): enlarged bird + headphones + beak + 2 sound rays, no book
    if size <= 48:
        # Headband
        d.arc([pt(64, 30), pt(176, 142)], start=195, end=345, fill=INK, width=sc(28))
        d.arc([pt(68, 34), pt(172, 138)], start=200, end=340, fill=SAGE, width=sc(14))

        # Wing
        wing = pts([(28, 96), (104, 122), (84, 158), (44, 136)])
        d.polygon(wing, fill=SAGE, outline=INK, width=sw)

        # Origami bird body
        body = pts([(74, 120), (112, 66), (168, 72), (186, 122), (162, 184), (72, 206), (92, 162), (56, 142)])
        d.polygon(body, fill=PAPER, outline=INK, width=sw)
        # Subtle lower origami fold
        fold = pts([(112, 150), (178, 144), (160, 182), (82, 198)])
        d.polygon(fold, fill=PAPER_SHADE)
        d.line(pts([(72, 206), (162, 184), (186, 122)]), fill=INK, width=sw)

        # Open amber beak
        beak = pts([(176, 100), (222, 92), (200, 122), (220, 144), (176, 138)])
        d.polygon(beak, fill=AMBER, outline=INK, width=sc(8))

        # Earcup
        d.ellipse([pt(66, 92), pt(128, 154)], fill=SAGE, outline=INK, width=sw)
        d.ellipse([pt(82, 108), pt(112, 138)], fill=SAGE_DARK)

        # Smiling eye arc
        d.arc([pt(138, 96), pt(164, 122)], start=190, end=350, fill=INK, width=sc(9))

        # Two crisp sound rays
        d.polygon(pts([(218, 78), (242, 62), (244, 76), (222, 86)]), fill=AMBER)
        d.polygon(pts([(220, 148), (244, 156), (240, 170), (218, 156)]), fill=AMBER)

        return im.resize((size, size), Image.Resampling.LANCZOS)

    # Large-size mode (64 / 128 / 256 px): full brand emblem with minimal open book & 3 sound rays
    # Minimal open book at bottom
    book_left = pts([(46, 206), (76, 188), (126, 196), (126, 224), (74, 218), (46, 228)])
    book_right = pts([(128, 196), (178, 188), (210, 206), (210, 228), (180, 218), (128, 224)])
    d.polygon(book_left, fill=PAPER, outline=INK, width=sc(8))
    d.polygon(book_right, fill=PAPER, outline=INK, width=sc(8))
    # Small amber bookmark ribbon
    d.polygon(pts([(156, 208), (174, 208), (174, 236), (165, 228), (156, 236)]), fill=AMBER, outline=INK, width=sc(5))

    # Headband
    d.arc([pt(76, 36), pt(166, 126)], start=192, end=348, fill=INK, width=sc(24))
    d.arc([pt(80, 40), pt(162, 122)], start=198, end=342, fill=SAGE, width=sc(11))

    # Origami wing
    wing = pts([(34, 82), (104, 108), (82, 144), (48, 118)])
    d.polygon(wing, fill=SAGE, outline=INK, width=sw)
    d.polygon(pts([(38, 86), (92, 108), (74, 120)]), fill=PAPER)

    # Origami bird body
    body = pts([(74, 112), (112, 62), (162, 68), (180, 112), (156, 162), (68, 182), (92, 146), (56, 126)])
    d.polygon(body, fill=PAPER, outline=INK, width=sw)
    # Origami facets
    d.polygon(pts([(110, 134), (172, 128), (154, 160), (78, 174)]), fill=PAPER_SHADE)
    d.polygon(pts([(74, 112), (112, 62), (162, 68), (180, 112), (156, 162), (68, 182), (92, 146), (56, 126)]), outline=INK, width=sw)

    # Soft cheek blush (only at >= 64px)
    d.ellipse([pt(126, 104), pt(148, 126)], fill=BLUSH)

    # Smiling eye
    d.arc([pt(136, 84), pt(160, 108)], start=195, end=345, fill=INK, width=sc(7))

    # Open amber beak
    beak_outer = pts([(168, 92), (208, 86), (188, 110), (204, 130), (168, 124)])
    d.polygon(beak_outer, fill=AMBER, outline=AMBER_DARK, width=sc(6))
    d.polygon(pts([(174, 98), (198, 94), (184, 110), (196, 122), (174, 118)]), fill=AMBER_DARK)

    # Headphones earcup
    d.ellipse([pt(72, 82), pt(124, 134)], fill=SAGE, outline=INK, width=sw)
    d.ellipse([pt(84, 94), pt(112, 122)], fill=SAGE_DARK)
    d.ellipse([pt(92, 98), pt(102, 108)], fill=PAPER)

    # Three golden sound rays
    d.polygon(pts([(208, 78), (226, 56), (234, 66), (214, 84)]), fill=AMBER)
    d.polygon(pts([(212, 98), (238, 90), (238, 104), (212, 106)]), fill=AMBER)
    d.polygon(pts([(210, 118), (236, 124), (230, 136), (208, 126)]), fill=AMBER)

    return im.resize((size, size), Image.Resampling.LANCZOS)


def _write_svg(path: Path):
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">
  <rect x="8" y="8" width="240" height="240" rx="56" fill="{BG_TEAL}"/>
  <!-- Minimal open book -->
  <polygon points="46,206 76,188 126,196 126,224 74,218 46,228" fill="{PAPER}" stroke="{INK}" stroke-width="8" stroke-linejoin="round"/>
  <polygon points="128,196 178,188 210,206 210,228 180,218 128,224" fill="{PAPER}" stroke="{INK}" stroke-width="8" stroke-linejoin="round"/>
  <polygon points="156,208 174,208 174,236 165,228 156,236" fill="{AMBER}" stroke="{INK}" stroke-width="5" stroke-linejoin="round"/>
  <!-- Headband -->
  <path d="M84,92 A44,44 0 0,1 160,92" fill="none" stroke="{INK}" stroke-width="22" stroke-linecap="round"/>
  <path d="M84,92 A44,44 0 0,1 160,92" fill="none" stroke="{SAGE}" stroke-width="10" stroke-linecap="round"/>
  <!-- Origami wing & body -->
  <polygon points="34,82 104,108 82,144 48,118" fill="{SAGE}" stroke="{INK}" stroke-width="9" stroke-linejoin="round"/>
  <polygon points="74,112 112,62 162,68 180,112 156,162 68,182 92,146 56,126" fill="{PAPER}" stroke="{INK}" stroke-width="9" stroke-linejoin="round"/>
  <polygon points="110,134 172,128 154,160 78,174" fill="{PAPER_SHADE}"/>
  <circle cx="137" cy="115" r="11" fill="{BLUSH}"/>
  <path d="M138,96 A12,12 0 0,1 158,96" fill="none" stroke="{INK}" stroke-width="7" stroke-linecap="round"/>
  <!-- Open amber beak -->
  <polygon points="168,92 208,86 188,110 204,130 168,124" fill="{AMBER}" stroke="{AMBER_DARK}" stroke-width="6" stroke-linejoin="round"/>
  <!-- Headphones earcup -->
  <circle cx="98" cy="108" r="26" fill="{SAGE}" stroke="{INK}" stroke-width="9"/>
  <circle cx="98" cy="108" r="14" fill="{SAGE_DARK}"/>
  <circle cx="97" cy="103" r="5" fill="{PAPER}"/>
  <!-- Sound rays -->
  <polygon points="208,78 226,56 234,66 214,84" fill="{AMBER}"/>
  <polygon points="212,98 238,90 238,104 212,106" fill="{AMBER}"/>
  <polygon points="210,118 236,124 230,136 208,126" fill="{AMBER}"/>
</svg>
'''
    path.write_text(svg, encoding="utf-8")


def main():
    ROOT.mkdir(exist_ok=True)
    _write_svg(ROOT / "app.svg")

    sizes = [256, 128, 64, 48, 32, 24, 16]
    rendered = {s: _render_size(s) for s in sizes}

    # High-res transparent PNG master
    rendered[256].save(ROOT / "app.png", format="PNG", optimize=True)

    # Multi-size ICO embedding each custom-crafted size directly
    rendered[256].save(
        ROOT / "app.ico",
        format="ICO",
        append_images=[rendered[s] for s in sizes[1:]],
    )


if __name__ == "__main__":
    main()
