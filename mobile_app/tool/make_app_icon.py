"""
Draws the Vishing Shield app icon and notification icon from the shield used on the investigator
dashboard (Font Awesome Free 6.4.0 "shield-halved", CC BY 4.0, https://fontawesome.com/license/free).

    python tool/make_app_icon.py          (run from mobile_app/, needs Pillow and numpy)

Writes:
  assets/icon/app_icon.png             1024x1024, purple shield on a dark rounded square
  assets/icon/app_icon_foreground.png  1024x1024, shield only, inside the adaptive-icon safe zone
  assets/icon/app_icon_monochrome.png  1024x1024, white shield (Android 13 themed icons)
  android/app/src/main/res/drawable-*/ic_stat_shield.png   white shield on transparent, 24-96 px
Then: dart run flutter_launcher_icons
"""
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
# viewBox 0 0 512 512
SHIELD_HALVED = ("M256 0c4.6 0 9.2 1 13.4 2.9L457.7 82.8c22 9.3 38.4 31 38.3 57.2c-.5 99.2-41.3 280.7-213.6 "
                 "363.2c-16.7 8-36.1 8-52.8 0C57.3 420.7 16.5 239.2 16 140c-.1-26.2 16.3-47.9 38.3-57.2L242.7 "
                 "2.9C246.8 1 251.4 0 256 0zm0 66.8V444.8C394 378 431.1 230.1 432 141.4L256 66.8l0 0z")
SHIELD = SHIELD_HALVED[:SHIELD_HALVED.index("zm") + 1]

DARK = (13, 17, 28)            # dashboard sidebar #0d111c
INDIGO_600 = (79, 70, 229)     # dashboard logo gradient: from-indigo-600 ...
INDIGO_400 = (129, 140, 248)   # ... to-indigo-400


def subpaths(d: str) -> list:
    """SVG path (M L H V C Z, absolute and relative) -> list of polygons in viewBox units."""
    tokens = re.findall(r"[MmLlHhVvCcZz]|-?(?:\d+\.?\d*|\.\d+)", d)
    out, poly, x, y, sx, sy, cmd, i = [], [], 0.0, 0.0, 0.0, 0.0, None, 0

    def num():
        nonlocal i
        i += 1
        return float(tokens[i - 1])

    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
        rel = cmd.islower()
        c = cmd.upper()
        if c == "Z":
            if poly:
                out.append(poly)
            poly, x, y = [], sx, sy
            continue
        if c == "M":
            if poly:
                out.append(poly)
            nx, ny = num(), num()
            x, y = (x + nx, y + ny) if rel else (nx, ny)
            sx, sy, poly = x, y, [(x, y)]
            cmd = "l" if rel else "L"            # further pairs are line-tos
        elif c == "L":
            nx, ny = num(), num()
            x, y = (x + nx, y + ny) if rel else (nx, ny)
            poly.append((x, y))
        elif c == "H":
            n = num()
            x = x + n if rel else n
            poly.append((x, y))
        elif c == "V":
            n = num()
            y = y + n if rel else n
            poly.append((x, y))
        elif c == "C":
            p = [num() for _ in range(6)]
            if rel:
                p = [p[k] + (x if k % 2 == 0 else y) for k in range(6)]
            x0, y0 = x, y
            for t in np.linspace(0, 1, 32)[1:]:
                mt = 1 - t
                poly.append((mt ** 3 * x0 + 3 * mt * mt * t * p[0] + 3 * mt * t * t * p[2] + t ** 3 * p[4],
                             mt ** 3 * y0 + 3 * mt * mt * t * p[1] + 3 * mt * t * t * p[3] + t ** 3 * p[5]))
            x, y = p[4], p[5]
    if poly:
        out.append(poly)
    return out


def shield_mask(d: str, size: int, height: float, ss: int = 4) -> Image.Image:
    """Even-odd filled shield, `height` = shield height as a fraction of `size`, centred."""
    big = size * ss
    scale = height * big / 512
    ox, oy = (big - 512 * scale) / 2, (big - 512 * scale) / 2
    acc = np.zeros((big, big), dtype=bool)
    for poly in subpaths(d):
        m = Image.new("1", (big, big), 0)
        ImageDraw.Draw(m).polygon([(ox + px * scale, oy + py * scale) for px, py in poly], fill=1)
        acc ^= np.array(m, dtype=bool)
    return Image.fromarray((acc * 255).astype(np.uint8), "L").resize((size, size), Image.LANCZOS)


def gradient(size: int) -> Image.Image:
    """Bottom-left indigo-600 to top-right indigo-400 (Tailwind bg-gradient-to-tr)."""
    yy, xx = np.mgrid[0:size, 0:size]
    t = ((xx + (size - 1 - yy)) / (2 * (size - 1)))[..., None]
    rgb = np.array(INDIGO_600) * (1 - t) + np.array(INDIGO_400) * t
    return Image.fromarray(rgb.astype(np.uint8), "RGB")


def main():
    icon_dir = ROOT / "assets" / "icon"
    icon_dir.mkdir(parents=True, exist_ok=True)
    n = 1024

    # Full icon: dark rounded square + purple shield-halved.
    icon = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    ss = 4
    corner = Image.new("L", (n * ss, n * ss), 0)
    ImageDraw.Draw(corner).rounded_rectangle((0, 0, n * ss - 1, n * ss - 1), radius=int(0.225 * n * ss), fill=255)
    icon.paste(Image.new("RGBA", (n, n), DARK + (255,)), (0, 0), corner.resize((n, n), Image.LANCZOS))
    icon.paste(gradient(n), (0, 0), shield_mask(SHIELD_HALVED, n, 0.62))
    icon.save(icon_dir / "app_icon.png")

    # Adaptive icon foreground (108 dp canvas, 66 dp safe circle): shield ~46 % of the canvas.
    fg = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    fg.paste(gradient(n), (0, 0), shield_mask(SHIELD_HALVED, n, 0.46))
    fg.save(icon_dir / "app_icon_foreground.png")

    mono = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    mono.paste(Image.new("RGBA", (n, n), (255, 255, 255, 255)), (0, 0), shield_mask(SHIELD_HALVED, n, 0.46))
    mono.save(icon_dir / "app_icon_monochrome.png")

    # Notification (status bar) icon: white solid shield on transparent; Android tints it.
    res = ROOT / "android" / "app" / "src" / "main" / "res"
    for folder, px in {"mdpi": 24, "hdpi": 36, "xhdpi": 48, "xxhdpi": 72, "xxxhdpi": 96}.items():
        out = res / f"drawable-{folder}"
        out.mkdir(exist_ok=True)
        img = Image.new("RGBA", (px, px), (255, 255, 255, 0))
        img.putalpha(shield_mask(SHIELD, px, 22 / 24, ss=16))
        img.save(out / "ic_stat_shield.png")
    print("icons written")


if __name__ == "__main__":
    main()
