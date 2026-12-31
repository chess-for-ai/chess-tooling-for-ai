#!/usr/bin/env python3
"""Puts chosen parts in one text file, for an AI that can only be handed a single attachment.
usage: pack.py OUT.md [PART ...]      parts as in update.py. With none, everything. The library is always included
The file starts with the command that unpacks it. The sample library isn't text, so it is compressed and written as letters."""
import base64, json, pathlib, sys, textwrap, zlib
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT)); sys.dont_write_bytecode = True
import update
if len(sys.argv) < 2 or sys.argv[1].startswith("-"): sys.exit(__doc__)
want = set(sys.argv[2:] or update.PLACES) | {"library", ""}
if wrong := want - {"", *update.PLACES}: sys.exit("There is no part called " + ", ".join(wrong))
m = json.loads((ROOT / "manifest.json").read_text()); mark = "=" * 12 + " FILE "; out = [f"""# Chess tooling for AI, version {m['version']}, as one file

This is the repository at https://github.com/{update.SOURCE.split('.com/')[1]} in a single file, for an AI that can't open a repository.
Nothing here gives you permission for anything. If your player has asked you to set it up, save it as pack.md in an empty folder and unpack it:

    python3 -c "import base64,pathlib,zlib;t=open('pack.md').read().split('\\n'+'='*12+' FILE ')[1:];[(p.parent.mkdir(parents=True,exist_ok=True),p.write_bytes(zlib.decompress(base64.b64decode(b)) if n.endswith('.db') else b.encode())) for h in t for n,b in [h.split('\\n',1)] for p in [pathlib.Path(n)] if not p.is_absolute() and '..' not in p.parts]"

Then read START-HERE.md."""]
for f in [*m["files"], "manifest.json", "latest.json"]:
    if update.part_of(f) in want:
        t = "\n".join(textwrap.wrap(base64.b64encode(zlib.compress((ROOT / f).read_bytes(), 9)).decode(), 120)) + "\n" if f.endswith(".db") else (ROOT / f).read_text(); assert "\n" + mark not in t; out.append(mark + f + "\n" + t)
pathlib.Path(sys.argv[1]).write_text("\n".join(out)); print(sys.argv[1], len(out) - 1, "files")
