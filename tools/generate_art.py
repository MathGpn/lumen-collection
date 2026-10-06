"""Generate the project's original vector illustrations. No network or raster assets."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from game.catalog import CATALOG  # noqa: E402

ORNAMENTS = {
    "leaf": '<path d="M122 70C94 59 96 35 105 29c26 11 30 26 17 41Z" fill="{color}"/><path d="M122 70c6-27 27-37 42-33-2 27-17 38-42 33Z" fill="{color}" opacity=".72"/><path d="m105 36 17 34 30-24" fill="none" stroke="#ffffff" stroke-opacity=".6" stroke-width="3"/>',
    "flower": '<g fill="{color}"><ellipse cx="122" cy="45" rx="10" ry="18"/><ellipse cx="108" cy="55" rx="10" ry="18" transform="rotate(-55 108 55)"/><ellipse cx="136" cy="55" rx="10" ry="18" transform="rotate(55 136 55)"/></g><circle cx="122" cy="58" r="10" fill="#fff1b5"/>',
    "cloud": '<path d="M81 70c-12-18 3-29 16-23 1-24 37-28 45-6 20-13 36 5 26 22 19 4 12 25-4 24H91c-18 0-21-14-10-17Z" fill="#fff" opacity=".88"/>',
    "rock": '<path d="m122 27 24 20-6 25-34 0-9-24Z" fill="{color}"/><path d="m122 27 1 41-17 4-9-24Z" fill="#fff" opacity=".2"/><path d="m123 68 23-21-6 25Z" fill="#34453e" opacity=".1"/>',
    "star": '<path d="m122 27 8 16 18 3-13 13 3 18-16-9-16 9 3-18-13-13 18-3Z" fill="#f2d17e" stroke="#fff7cb" stroke-width="2"/>',
    "wing": '<path d="M89 108C60 91 49 62 58 46c25 6 41 28 44 47M153 108c29-17 40-46 31-62-25 6-41 28-44 47" fill="{color}" opacity=".9"/><path d="m62 55 32 40m85-40-32 40" stroke="#fff" stroke-opacity=".5" fill="none" stroke-width="4" stroke-linecap="round"/>',
    "drop": '<path d="M122 24c-7 15-18 22-18 34a18 18 0 0 0 36 0c0-12-11-19-18-34Z" fill="{color}"/><path d="M117 47c-6 7-8 14-2 18" stroke="#fff" stroke-opacity=".5" fill="none" stroke-width="4" stroke-linecap="round"/>',
    "crown": '<path d="m91 68-5-28 24 14 12-28 13 28 25-14-7 28Z" fill="#e2bb68" stroke="#fae7ac" stroke-width="3"/><circle cx="122" cy="60" r="5" fill="#fff4c0"/>',
}


def draw_creature(index, slug, name, rarity, description, color, motif):
    width = 58 + (index % 4) * 3
    left = 120 - width
    body = f"M{left} 139C{left - 3} 103 90 70 120 70s{width + 3} 31 {width} 69c6 34-8 49-{width} 49s-{width + 6}-15-{width}-49Z"
    ear = ""
    if index % 3 == 0:
        ear = f'<path d="M78 107 74 61l33 27m55 19 4-46-33 27" fill="{color}"/><path d="m80 90-2-20 17 18m65 2 2-20-17 18" stroke="#fff" stroke-opacity=".45" stroke-width="4" fill="none"/>'
    elif index % 3 == 1:
        ear = f'<ellipse cx="80" cy="98" rx="17" ry="24" fill="{color}" transform="rotate(-25 80 98)"/><ellipse cx="161" cy="98" rx="17" ry="24" fill="{color}" transform="rotate(25 161 98)"/>'
    eye_y = 130 + index % 3 * 2
    extras = ""
    if rarity in ("rare", "epic", "legendary", "superlegend"):
        extras = f'<g fill="{color}" opacity=".7"><path d="m48 87 3 8 8 3-8 3-3 8-3-8-8-3 8-3Z"/><path d="m187 48 3 8 8 3-8 3-3 8-3-8-8-3 8-3Z"/></g>'
    if rarity in ("legendary", "superlegend"):
        extras += '<ellipse cx="120" cy="116" rx="91" ry="72" fill="none" stroke="#dabb75" stroke-width="1.3" stroke-dasharray="3 7" transform="rotate(-22 120 116)"/><circle cx="39" cy="151" r="4" fill="#e3c382"/><circle cx="201" cy="79" r="4" fill="#e3c382"/>'
    if rarity == "superlegend":
        extras += '<circle cx="120" cy="116" r="99" fill="none" stroke="#d99bbe" stroke-width="2"/><path d="m120 7 5 12-5 12-5-12Z" fill="#edd083"/>'
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 240" role="img" aria-labelledby="title"><title id="title">{name}, esprit de Lumen</title>
<defs><radialGradient id="halo"><stop stop-color="{color}" stop-opacity=".22"/><stop offset="1" stop-color="{color}" stop-opacity="0"/></radialGradient><linearGradient id="body" x1="0" y1="0" x2=".8" y2="1"><stop stop-color="#fffef4"/><stop offset=".48" stop-color="{color}" stop-opacity=".52"/><stop offset="1" stop-color="{color}"/></linearGradient><filter id="shadow" x="-30%" y="-30%" width="160%" height="170%"><feDropShadow dx="0" dy="7" stdDeviation="6" flood-color="{color}" flood-opacity=".2"/></filter></defs>
<circle cx="120" cy="126" r="104" fill="url(#halo)"/>{extras}<ellipse cx="120" cy="205" rx="48" ry="6" fill="{color}" opacity=".18"/>
{ear}{ORNAMENTS[motif].format(color=color)}<g filter="url(#shadow)"><ellipse cx="83" cy="182" rx="17" ry="12" fill="{color}"/><ellipse cx="158" cy="182" rx="17" ry="12" fill="{color}"/><path d="{body}" fill="url(#body)" stroke="{color}" stroke-width="1"/><ellipse cx="91" cy="149" rx="22" ry="15" fill="#fff" opacity=".12"/><path d="M78 146c-17 4-18 17-10 21m105-21c17 4 18 17 10 21" stroke="{color}" stroke-width="12" stroke-linecap="round" fill="none"/></g>
<ellipse cx="99" cy="{eye_y}" rx="4.7" ry="6.3" fill="#34473f"/><ellipse cx="143" cy="{eye_y}" rx="4.7" ry="6.3" fill="#34473f"/><circle cx="100" cy="{eye_y - 2}" r="1.4" fill="#fff"/><circle cx="144" cy="{eye_y - 2}" r="1.4" fill="#fff"/>
<ellipse cx="87" cy="146" rx="9" ry="4.5" fill="#dd9692" opacity=".43"/><ellipse cx="155" cy="146" rx="9" ry="4.5" fill="#dd9692" opacity=".43"/><path d="M115 146q6 7 12 0" fill="none" stroke="#516454" stroke-width="2.3" stroke-linecap="round"/><ellipse cx="104" cy="92" rx="14" ry="7" transform="rotate(-25 104 92)" fill="#fff" opacity=".38"/>
<g fill="{color}" opacity=".35"><circle cx="54" cy="168" r="2"/><circle cx="177" cy="178" r="2.5"/><circle cx="69" cy="53" r="2"/></g></svg>'''


if __name__ == "__main__":
    destination = ROOT / "static" / "game" / "creatures"
    destination.mkdir(parents=True, exist_ok=True)
    for index, entry in enumerate(CATALOG):
        (destination / f"{entry[0]}.svg").write_text(draw_creature(index, *entry), encoding="utf-8")
    print(f"{len(CATALOG)} illustrations SVG originales générées.")
