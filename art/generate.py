#!/usr/bin/env python3
"""Draw the distro's own artwork: logo, app icons and wallpapers.

Everything here is original and generated from code, so you can change a
colour and re-run:   python3 art/generate.py
Needs rsvg-convert (librsvg) and ImageMagick for the wallpapers only.
"""
import math
import random
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "airootfs/usr/share"
APPS = ROOT / "icons/Poui/scalable/apps"
PLACES = ROOT / "icons/Poui/scalable/places"
WALL = ROOT / "wallpapers"

GOLD, GOLD_D, INK, CREAM = "#F6C244", "#E08E1B", "#17324A", "#FFF8E7"

# Every icon sits on a "leaf": three round corners and one tight one.
LEAF = "M22 6H42A16 16 0 0 1 58 22V53A5 5 0 0 1 53 58H22A16 16 0 0 1 6 42V22A16 16 0 0 1 22 6Z"


def blossom(cx, cy, r, fill, centre):
    petals = "".join(
        f'<ellipse cx="{cx}" cy="{cy - r * .56:.2f}" rx="{r * .36:.2f}" ry="{r * .46:.2f}" '
        f'fill="{fill}" transform="rotate({72 * i} {cx} {cy})"/>' for i in range(5))
    return petals + f'<circle cx="{cx}" cy="{cy}" r="{r * .24:.2f}" fill="{centre}"/>'


def tile(top, bottom, glyph):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">'
            f'<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{top}"/>'
            f'<stop offset="1" stop-color="{bottom}"/></linearGradient></defs>'
            f'<path d="{LEAF}" fill="url(#g)"/>{glyph}</svg>\n')


W = 'fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"'
F = 'fill="#fff"'

gear = "".join(f'<rect x="29" y="13" width="6" height="9" rx="2" {F} transform="rotate({45 * i} 32 32)"/>'
               for i in range(8))

ICONS = {
    # name: (top colour, bottom colour, white glyph)
    "system-file-manager": ("#3BA7A0", "#1C6E78",
        f'<path d="M15 23a4 4 0 0 1 4-4h8l5 5h13a4 4 0 0 1 4 4v14a4 4 0 0 1-4 4H19a4 4 0 0 1-4-4Z" {F}/>'
        '<path d="M15 31h34" stroke="#1C6E78" stroke-width="2.5"/>'),
    "firefox": None,  # keep Mozilla's own icon
    "utilities-terminal": ("#2C4A63", "#142B3F", f'<path d="M18 23l9 9-9 9M32 42h14" {W}/>'),
    "preferences-system": ("#8A97A6", "#566473",
        gear + f'<circle cx="32" cy="32" r="12" {F}/><circle cx="32" cy="32" r="5" fill="#66747F"/>'),
    "accessories-text-editor": ("#F2A35E", "#CF6A2E", f'<path d="M20 22h24M20 32h24M20 42h13" {W}/>'),
    "accessories-calculator": ("#6C7F93", "#3E5063",
        f'<rect x="19" y="16" width="26" height="9" rx="2.5" {F}/>' + "".join(
            f'<circle cx="{22 + 10 * x}" cy="{33 + 10 * y}" r="3.4" {F}/>' for x in range(3) for y in range(2))),
    "multimedia-photo-viewer": ("#7BB661", "#3F7F45",
        f'<circle cx="42" cy="22" r="5" {F}/><path d="M13 46l13-18 9 12 5-6 11 12Z" {F}/>'),
    "multimedia-video-player": ("#D9607A", "#9C3357",
        f'<path d="M25 20.5v23a2 2 0 0 0 3 1.7l19-11.500a2 2 0 0 0 0-3.400L28 18.800a2 2 0 0 0-3 1.700Z" {F}/>'),
    "system-software-install": ("#4F8FD0", "#2A5C9E", f'<path d="M32 16v22M22 29l10 10 10-10M18 47h28" {W}/>'),
    "utilities-system-monitor": ("#2F9E7A", "#17614F", f'<path d="M13 34h9l5-13 9 24 5-11h10" {W}/>'),
    "system-os-installer": ("#F0B63A", "#C97816",
        f'<rect x="16" y="35" width="32" height="12" rx="4" {F}/><circle cx="41" cy="41" r="2.200" fill="#C97816"/>'
        f'<path d="M32 15v14M26 24l6 6 6-6" {W}/>'),
    "desktop-ai": (("#24506F", "#122C42", blossom(32, 32, 21, GOLD, GOLD_D))),
}
ALIASES = {
    "system-file-manager": ["org.kde.dolphin"],
    "utilities-terminal": ["org.kde.konsole"],
    "preferences-system": ["systemsettings"],
    "accessories-text-editor": ["org.kde.kwrite", "kate", "kwrite", "org.kde.kate"],
    "accessories-calculator": ["org.kde.kcalc", "kcalc"],
    "multimedia-photo-viewer": ["org.kde.gwenview", "gwenview"],
    "multimedia-video-player": ["haruna", "org.kde.haruna"],
    "system-software-install": ["plasmadiscover", "org.kde.discover"],
    "utilities-system-monitor": ["org.kde.plasma-systemmonitor"],
    "system-os-installer": ["calamares"],
}

INDEX = """[Icon Theme]
Name={name}
Comment=Original leaf-shaped icons, falling back to Breeze
Inherits={base},hicolor
Directories=scalable/apps,scalable/places

[scalable/apps]
Context=Applications
Size=64
MinSize=22
MaxSize=512
Type=Scalable

[scalable/places]
Context=Places
Size=64
MinSize=16
MaxSize=512
Type=Scalable
"""


def icons():
    for d in (APPS, PLACES):
        d.mkdir(parents=True, exist_ok=True)
    for name, spec in ICONS.items():
        if spec is None:
            continue
        # Real files, not symlinks: GitHub's web upload drops symlinks.
        for n in [name, *ALIASES.get(name, [])]:
            (APPS / f"{n}.svg").write_text(tile(*spec))
    logo = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">'
            + blossom(32, 33, 29, GOLD, GOLD_D) + "</svg>\n")
    (PLACES / "distro-logo.svg").write_text(logo)
    (APPS / "distro-logo.svg").write_text(logo)
    base = ROOT / "icons"
    # Also in hicolor, so these two show up whatever icon theme is chosen.
    common = base / "hicolor/scalable/apps"
    common.mkdir(parents=True, exist_ok=True)
    (common / "distro-logo.svg").write_text(logo)
    (common / "desktop-ai.svg").write_text(tile(*ICONS["desktop-ai"]))
    (base / "Poui/index.theme").write_text(INDEX.format(name="Poui", base="breeze"))
    (base / "Poui-dark").mkdir(exist_ok=True)
    (base / "Poui-dark/index.theme").write_text(
        "[Icon Theme]\nName=Poui Dark\nComment=Poui icons for dark mode\n"
        "Inherits=Poui,breeze-dark,hicolor\nDirectories=\n")


def ridge(rng, base, amp, w=3840, h=2160, step=24):
    """One mountain silhouette made of a few summed waves."""
    ph = [rng.uniform(0, 6.28) for _ in range(5)]
    pts = []
    for x in range(0, w + step, step):
        t = x / w * 6.28
        y = base - amp * (.52 * math.sin(t * .9 + ph[0]) + .28 * math.sin(t * 2.1 + ph[1])
                          + .13 * math.sin(t * 4.7 + ph[2]) + .05 * math.sin(t * 11 + ph[3])
                          + .025 * math.sin(t * 23 + ph[4]))
        pts.append(f"{x},{y:.1f}")
    return f"M0,{h} L" + " L".join(pts) + f" L{w},{h}Z"


def wallpaper(name, title, sky, hills, sun, bloom, star=False):
    rng = random.Random(11)
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 3840 2160" width="3840" height="2160"><defs>'
           '<linearGradient id="s" x1="0" y1="0" x2="0" y2="1">'
           + "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in sky) + "</linearGradient>"
           f'<radialGradient id="h"><stop offset="0" stop-color="{sun}" stop-opacity=".7"/>'
           f'<stop offset=".35" stop-color="{sun}" stop-opacity=".28"/>'
           f'<stop offset=".7" stop-color="{sun}" stop-opacity=".06"/>'
           f'<stop offset="1" stop-color="{sun}" stop-opacity="0"/></radialGradient></defs>'
           '<rect width="3840" height="2160" fill="url(#s)"/>']
    if star:
        out += [f'<circle cx="{rng.randrange(3840)}" cy="{rng.randrange(1050)}" r="{rng.uniform(1, 3):.1f}" '
                f'fill="#fff" opacity="{rng.uniform(.25, .85):.2f}"/>' for _ in range(170)]
    out.append(f'<circle cx="2620" cy="960" r="900" fill="url(#h)"/><circle cx="2620" cy="960" r="150" fill="{sun}"/>')
    for i, c in enumerate(hills):
        out.append(f'<path d="{ridge(rng, 1130 + i * 205, 175 - i * 12)}" fill="{c}"/>')
        if i >= 2:  # poui trees in flower, scattered over the nearer hills
            for _ in range(40 - i * 5):
                x, y = rng.randrange(3840), 1130 + i * 205 + rng.randrange(70, 200)
                s = rng.uniform(13, 21) * (i - .6)
                if y > 2120:
                    continue
                for _ in range(42):
                    a, d = rng.uniform(0, 6.28), rng.uniform(0, 1)
                    out.append(f'<circle cx="{x + math.cos(a) * s * d * 1.5:.0f}" cy="{y + math.sin(a) * s * d * .85:.0f}" '
                               f'r="{s * rng.uniform(.15, .3):.0f}" fill="{rng.choice(bloom)}"/>')
    out.append("</svg>")
    d = WALL / name / "contents/images"
    d.mkdir(parents=True, exist_ok=True)
    svg = Path("/tmp") / f"{name}.svg"
    svg.write_text("".join(out))
    subprocess.run(["rsvg-convert", "-o", f"/tmp/{name}.png", str(svg)], check=True)
    subprocess.run(["convert", f"/tmp/{name}.png", "-quality", "90", str(d / "3840x2160.jpg")], check=True)
    (WALL / name / "metadata.json").write_text(
        '{\n  "KPlugin": {\n    "Id": "%s",\n    "Name": "%s",\n    "License": "CC-BY-SA-4.0"\n  }\n}\n' % (name, title))


if __name__ == "__main__":
    icons()
    wallpaper("PouiDay", "Poui Morning",
              [(0, "#5DA9C9"), (.35, "#A9D6DC"), (.6, "#FCE7BF")],
              ["#8DBDBF", "#5F9D9F", "#3C7C78", "#255F58", "#164640"], "#FFF3CF", ["#F6C244", "#FBD66B", "#E9A72C"])
    wallpaper("PouiNight", "Poui Evening",
              [(0, "#0D1B33"), (.35, "#2B3560"), (.6, "#B0637A")],
              ["#4B4A72", "#33395F", "#212C4B", "#152038", "#0B1426"], "#F7D9A8", ["#C98F2B", "#E0AC48", "#9C6A1E"], True)
