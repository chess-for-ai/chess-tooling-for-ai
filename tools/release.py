#!/usr/bin/env python3
"""For the maintainer. Writes manifest.json (a fingerprint of every file) and puts the manifest's own fingerprint in latest.json.
usage: release.py VERSION      describe the release at the top of latest.json first, then commit, push and tag it vVERSION
       release.py --check      fails if any file no longer matches manifest.json"""
import hashlib, json, pathlib, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parent.parent; NOT = {"manifest.json", "latest.json"}
digest = lambda b: hashlib.sha256(b).hexdigest()
def files():
    listed = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    return {f: digest((ROOT / f).read_bytes()) for f in sorted(filter(None, listed)) if f not in NOT and not f.startswith(".") and (ROOT / f).exists()}
if len(sys.argv) != 2: sys.exit(__doc__)
if sys.argv[1] == "--check":
    was = json.loads((ROOT / "manifest.json").read_text())["files"]; now = files(); bad = [f for f in {**was, **now} if was.get(f) != now.get(f)]
    seal = digest((ROOT / "manifest.json").read_bytes()) == json.loads((ROOT / "latest.json").read_text())["releases"][0]["manifest"]
    print("changed since the manifest: " + ", ".join(bad) if bad else "every file matches" + ("" if seal else ", but latest.json has another fingerprint for the manifest")); sys.exit(bool(bad) or not seal)
latest = json.loads((ROOT / "latest.json").read_text()); top = latest["releases"][0]
if top["version"] != sys.argv[1]: sys.exit(f"The top entry in latest.json is {top['version']}, not {sys.argv[1]}. Describe the new release there first.")
text = json.dumps({"version": sys.argv[1], "files": files()}, indent=1) + "\n"; (ROOT / "manifest.json").write_text(text); top["manifest"] = digest(text.encode())
(ROOT / "latest.json").write_text(json.dumps(latest, indent=1, ensure_ascii=False) + "\n"); print(f"{sys.argv[1]}: {len(files())} files")
