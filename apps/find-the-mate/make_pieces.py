#!/usr/bin/env python3
"""Write pieces.html: twelve chess pieces as inline SVG symbols.
usage: make_pieces.py [set] [white_fill black_fill]      needs: pip install chess
maestro is the default. It, staunty, gioco and tatiana are downloaded once from the
Lichess repository and kept in pieces-SET.json. They can't be used for anything
commercial. celtic can: it is in celtic.txt and needs no download, so it is also
what you get if the download fails."""
import json, pathlib, re, sys, urllib.request
import chess.svg

COMMIT = "dcf31c453511e14f03e6f99ea0799ee3609d398d"
URL = f"https://raw.githubusercontent.com/lichess-org/lila/{COMMIT}/public/piece/"
# brightness (0-1) of the main fill in each original, white then black
MAIN = {"maestro": (.899, .314), "staunty": (.941, .354), "celtic": (.881, .306),
        "gioco": (.749, .317), "tatiana": (.914, .329), "built-in": (1, .12)}
CREDIT = {"celtic": "celtic by Maurizio Monge, MIT", "built-in": "Colin M.L. Burnett, CC BY-SA 3.0"}

args = sys.argv[1:]
name = args.pop(0) if args and not args[0].startswith("#") else "maestro"
WHITE, BLACK = args if len(args) == 2 else ("#e1e0d8", "#b34f6d")
LINE = (18, 6, 10)                                 # outlines end up this dark

def rgb(h):
    h = h.lstrip("#")
    h = "".join(c * 2 for c in h) if len(h) == 3 else h
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]

def mix(a, b, t):
    t = max(0, min(1, t))
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))

def recolour(svg, main, fill):
    """Keep the shading: black stays the outline, the main fill becomes `fill`."""
    base = rgb(fill)
    light = [v + (255 - v) * .7 for v in base]
    def one(m):
        r, g, b = rgb(m[0])
        l = (.299 * r + .587 * g + .114 * b) / 255
        return mix(LINE, base, l / main) if l <= main else mix(base, light, (l - main) / (1 - main + .01))
    svg = re.sub(r'(?<=[:"\s])(black|white)(?=[;"\s])',
                 lambda m: {"black": "#000000", "white": "#ffffff"}[m[1]], svg)
    svg = re.sub(r"rgb\((\d+)[, ]+(\d+)[, ]+(\d+)\)",
                 lambda m: "#%02x%02x%02x" % tuple(map(int, m.groups())), svg)
    return re.sub(r'(?<!url\()(?<!href=")#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})(?=[;"\'\s])', one, svg)

def fetch(set_):
    if set_ == "built-in":
        return {k: '<svg viewBox="0 0 45 45">'
                + re.sub(r'\s(?:id|class)="[^"]*"', "", v)
                    .replace("fill:#000000", "fill:#1f1f1f").replace('fill="#000"', 'fill="#1f1f1f"') + "</svg>"
                for k, v in chess.svg.PIECES.items()}
    if set_ == "celtic":
        lines = pathlib.Path(__file__).with_name("celtic.txt").read_text().splitlines()
        named = dict(line.split(" ", 1) for line in lines if line[:1] in "wb")
        return {k: named[("w" if k.isupper() else "b") + k.upper()] for k in "KQRBNPkqrbnp"}
    kept = pathlib.Path(f"pieces-{set_}.json")
    if kept.exists(): return json.loads(kept.read_text())
    got = {}
    for k in "KQRBNPkqrbnp":
        f = f"{set_}/{'w' if k.isupper() else 'b'}{k.upper()}.svg"
        got[k] = urllib.request.urlopen(URL + f, timeout=30).read().decode()
    kept.write_text(json.dumps(got))
    return got

def symbol(key, svg):
    svg = re.sub(r"<\?xml.*?\?>|<!--.*?-->|<!DOCTYPE.*?>|<metadata.*?</metadata>", "", svg, flags=re.S)
    root, body = re.search(r"<svg\b([^>]*)>(.*)</svg>", svg, re.S).groups()
    # ids repeat between files, so give each piece its own
    for i in set(re.findall(r'\bid="([^"]+)"', body)):
        n = f"{key}-{i}"
        body = (body.replace(f'id="{i}"', f'id="{n}"').replace(f"url(#{i})", f"url(#{n})")
                    .replace(f'href="#{i}"', f'href="#{n}"'))
    box = re.search(r'viewBox="([^"]+)"', root)
    if box:
        box = box[1]
    else:
        w, h = (re.search(rf'\b{a}="([\d.]+)', root)[1] for a in ("width", "height"))
        box = f"0 0 {w} {h}"
    keep = " ".join(re.findall(r'\b(?:fill|stroke|style|fill-rule|clip-rule|stroke-[a-z]+|shape-rendering)="[^"]*"', root))
    return f'<symbol id="p{key}" viewBox="{box}"><g {keep}>{body.strip()}</g></symbol>'

try:
    art = fetch(name)
except Exception as e:
    print(f"could not get {name} ({e!r}); using celtic this time")
    name = "celtic"
    art = fetch(name)
out = [symbol(k, recolour(v, MAIN[name][k.islower()], BLACK if k.islower() else WHITE))
       for k, v in art.items()]
with open("pieces.html", "w") as f:
    f.write('<svg width="0" height="0" style="position:absolute" aria-hidden="true" '
            'xmlns:xlink="http://www.w3.org/1999/xlink"><defs>' + "".join(out) + "</defs></svg>\n")
print(f"wrote pieces.html: {len(out)} pieces, set {name}")
credit = "Pieces: " + CREDIT.get(name, f"{name} by sadsnake1, CC BY-NC-SA 4.0") + ", recoloured."
with open("credit.txt", "w") as f:
    f.write(credit)
print(credit)
