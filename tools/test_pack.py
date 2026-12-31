#!/usr/bin/env python3
"""For the maintainer. Packs the repository into one file, unpacks it the way that file says to, and tests what comes out.
usage: library/.venv/bin/python tools/test_pack.py"""
import hashlib, json, pathlib, re, subprocess, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parent.parent; bad = 0
def check(name, ok, detail=""):
    global bad; bad += not ok; print(("pass  " if ok else "FAIL  ") + name + ("" if ok else f"\n      {detail}"))
for parts in (["library", "coach"], []):
    with tempfile.TemporaryDirectory() as d:
        D = pathlib.Path(d); name = " ".join(parts) or "everything"; run = lambda *c: subprocess.run(c, cwd=D, capture_output=True, text=True)
        r = run(sys.executable, "-B", str(ROOT / "tools/pack.py"), "pack.md", *parts); check(f"{name}: packs", r.returncode == 0, r.stderr)
        r = run("sh", "-c", re.search(r"^    (python3 -c .*)$", (D / "pack.md").read_text(), re.M)[1]); check(f"{name}: its own command unpacks it", r.returncode == 0, r.stderr)
        want = json.loads((D / "manifest.json").read_text())["files"]; there = {str(p.relative_to(D)) for p in D.rglob("*") if p.is_file()} - {"pack.md", "manifest.json", "latest.json"}
        check(f"{name}: every file is exactly right", all(hashlib.sha256((D / f).read_bytes()).hexdigest() == want.get(f) for f in there), there)
        left_out = {f.split("/")[1 if f.startswith("apps/") else 0] for f in set(want) - there}; check(f"{name}: only the parts not asked for are missing", left_out == ({"after-the-game", "hold-the-win", "find-the-mate", "build-your-own"} if parts else set()), left_out)
        r = run(sys.executable, "-B", "library/test_library.py"); check(f"{name}: the library test passes", r.returncode == 0, (r.stdout + r.stderr)[-600:])
        r = run(sys.executable, "-B", "coach/run_tests.py"); check(f"{name}: the coach tests pass", r.returncode == 0, (r.stdout + r.stderr)[-600:])
        r = run(sys.executable, "-B", "update.py", "setup", "--parts", "library,coach"); check(f"{name}: updates can be set up", r.returncode == 0, r.stdout + r.stderr)
print(f"{bad} failed"); sys.exit(bool(bad))
