#!/usr/bin/env python3
"""Looks for a newer version of the parts installed here, and installs it when the player has agreed.
usage: update.py setup --parts library,coach,... [--auto] [--after PART "command"]...   once, after asking the player
       update.py check                 nightly. Prints nothing unless there is something to say
       update.py get [--approved]      download, check, install and test. Goes back by itself if anything fails
       update.py undo                  go back to the version before the last update
       update.py skip VERSION          the player said no to this one
parts: library, coach, after-the-game, hold-the-win, find-the-mate, build-your-own
--auto: the player agreed to updates being installed without asking each time. It never covers what "check" says to ask about.
--after: the command that builds this part. It runs in the part's folder after each update, with settings.sh loaded. Repeat it for each app you host.
--approved: the player said yes to this update.
exit codes: 0 fine, 2 ask the player first (the reasons are printed), 1 something failed.
It only changes files that came from the repository. The player's library, reviews, settings and host.js are never touched."""
import hashlib, json, pathlib, re, shlex, shutil, subprocess, sys, urllib.request

SOURCE = "https://raw.githubusercontent.com/chess-for-ai/chess-tooling-for-ai"      # the only place updates come from
HERE = pathlib.Path(__file__).resolve().parent; WORK = HERE / ".update"; STATE = WORK / "settings.json"; OLD = WORK / "previous"
PLACES = {"library": "library", "coach": "coach", "after-the-game": "apps/after-the-game", "hold-the-win": "apps/hold-the-win", "find-the-mate": "apps/find-the-mate", "build-your-own": "build-your-own"}
digest = lambda b: hashlib.sha256(b).hexdigest(); number = lambda v: tuple(int(x) for x in v.split("."))
hosts = lambda texts: {h.lower() for t in texts for h in re.findall(r"https?://([\w.-]+\.\w+)", t)}
state = lambda: json.loads(STATE.read_text()) if STATE.exists() else {}
def save(s): WORK.mkdir(exist_ok=True); STATE.write_text(json.dumps(s, indent=1))
def manifest(): return json.loads((HERE / "manifest.json").read_text())
def fetch(path):
    with urllib.request.urlopen(f"{state().get('source') or SOURCE}/{path}", timeout=30) as r: return r.read()

def part_of(path):
    """Which part a file belongs to. Files at the top belong to everyone."""
    return next((p for p, d in PLACES.items() if path.startswith(d + "/")), "")
def ours(files):
    """The files of the parts installed here. Refuses a path that could land outside this folder."""
    for f in files:
        if f.startswith(("/", ".")) or ".." in f.split("/") or "\\" in f or ":" in f: sys.exit(f"The new version lists a file outside its own folder ({f}), so it wasn't used. Tell the player.")
    return {f: h for f, h in files.items() if part_of(f) in ["", *state()["parts"]]}
def edited(): return [f for f, h in ours(manifest()["files"]).items() if (HERE / f).exists() and digest((HERE / f).read_bytes()) != h]

def newer():
    """Every release after this one, newest first, so nothing in a skipped release goes unmentioned."""
    return sorted((r for r in json.loads(fetch("main/latest.json"))["releases"] if number(r["version"]) > number(manifest()["version"])), key=lambda r: number(r["version"]), reverse=True)
def news(l, key):
    """What changed in the parts installed here."""
    return [x for r in l for p, xs in r.get(key, {}).items() if p in ["all", *state()["parts"]] for x in xs]
def reasons(l):
    """Why the player has to be asked. A release can add a reason here, and can never take one away."""
    o = [] if state().get("auto") else ["the player hasn't agreed to automatic updates"]
    o += ["it is a breaking change: " + x for x in news(l, "breaking")] + ["it needs something new: " + x for x in news(l, "needs")]
    if number(l[0]["version"])[0] != number(manifest()["version"])[0]: o.append("it is a new major version")
    if e := edited(): o.append("these files were changed here, and the update would drop that: " + ", ".join(e))
    return o

def setup(a):
    s, parts = state(), None
    if "--parts" in a: parts = [p for p in a[a.index("--parts") + 1].split(",") if p]
    s["parts"] = parts or s.get("parts") or sys.exit("Say which parts are installed, for example: --parts library,coach")
    if wrong := [p for p in s["parts"] if p not in PLACES]: sys.exit("There is no part called " + ", ".join(wrong) + ". The parts are " + ", ".join(PLACES))
    if "library" not in s["parts"]: sys.exit("Every other part needs the library, so it has to be in the list.")
    s["auto"] = "--auto" in a; s["after"] = {a[i + 1]: a[i + 2] for i, x in enumerate(a) if x == "--after"} or s.get("after", {})
    if wrong := [p for p in s["after"] if p not in s["parts"]]: sys.exit("--after names a part that isn't in the list: " + ", ".join(wrong))
    save(s); print(f"Version {manifest()['version']}: {', '.join(s['parts'])}. Automatic updates are {'on' if s['auto'] else 'off'}. Now run update.py check every night.")

def ready():
    if not state().get("parts"): sys.exit("Run update.py setup first.")
def check(a):
    ready(); s = state()
    try: l = newer()
    except Exception as e:
        s["failed"] = s.get("failed", 0) + 1; save(s)
        return print(f"The nightly update check has failed 7 times in a row: {e}") if s["failed"] == 7 else None
    if s.pop("failed", 0): save(s)
    if not l or s.get("skip") == l[0]["version"] or not (new := news(l, "new") + news(l, "breaking") + news(l, "needs")): return
    print(f"UPDATE: {l[0]['version']} is out. This copy is {manifest()['version']}. New in the parts installed here:\n" + "\n".join("- " + x for x in new))
    if agent := news(l, "agent"): print("\nFor the agent:\n" + "\n".join("- " + x for x in agent))
    why = reasons(l); print("\nASK FIRST, because " + "; ".join(why) + "." if why else "\nThe player's standing permission covers this one. Run: update.py get"); sys.exit(2 if why else 0)

def put_back():
    """Return to the files kept before the last update."""
    was = json.loads((OLD / "list.json").read_text())
    for f in was["added"]: (HERE / f).unlink(missing_ok=True)
    for f in was["kept"]: (HERE / f).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(OLD / "files" / f, HERE / f)
    for p in was["sites"]: shutil.rmtree(HERE / PLACES[p] / "site", ignore_errors=True); shutil.copytree(OLD / "sites" / p, HERE / PLACES[p] / "site")
def tests(parts):
    """What has to pass before an update counts: each part's own quick test, then the build command given for it."""
    python = HERE / "library/.venv/bin/python"; python = str(python if python.exists() else sys.executable); jobs = [("library", [python, "test_library.py"])]; load = f". {shlex.quote(str(HERE / 'settings.sh'))}; " if (HERE / "settings.sh").exists() else ""
    if "coach" in parts: jobs.append(("coach", [python, "run_tests.py"]))
    return jobs + [(p, ["sh", "-c", load + c]) for p, c in state().get("after", {}).items()] + ([("after-the-game", ["node", "test_review.js"])] if "after-the-game" in state().get("after", {}) else [])

def get(a):
    ready()
    try: l = newer()
    except Exception as e: sys.exit(f"Couldn't look for updates: {e}")
    if not l: return print("Already up to date.")
    why, v, yes = reasons(l), l[0]["version"], "--approved" in a
    if why and not yes: print("Not downloaded. Ask first, because " + "; ".join(why) + "."); sys.exit(2)
    at = l[0].get("commit", "")      # the exact state of the repository that was released. It can't be changed afterwards
    if not re.fullmatch("[0-9a-f]{40}", at): sys.exit(f"Version {v} doesn't say which commit it is, so nothing was changed. Try again tomorrow, and tell the player if it happens twice.")
    raw = fetch(f"{at}/manifest.json")
    if digest(raw) != l[0]["manifest"]: sys.exit(f"The list of files for {v} doesn't match its fingerprint, so nothing was changed. Try again tomorrow, and tell the player if it happens twice.")
    want, have = ours(json.loads(raw)["files"]), ours(manifest()["files"]); new = {}
    for f, h in want.items():
        if (HERE / f).exists() and digest((HERE / f).read_bytes()) == h: continue
        new[f] = fetch(f"{at}/{f}")
        if digest(new[f]) != h: sys.exit(f"{f} doesn't match its fingerprint, so nothing was changed. Try again tomorrow, and tell the player if it happens twice.")
    text = lambda b: b.decode(errors="replace"); before = hosts(text((HERE / f).read_bytes()) for f in have if (HERE / f).exists() and not f.endswith(".db")); fresh = sorted(hosts(text(b) for f, b in new.items() if not f.endswith(".db")) - before)      # a database is data: nothing in it is ever contacted
    if fresh and not yes: print("Not installed. The new version mentions web addresses the old one didn't: " + ", ".join(fresh) + ". Read why, then ask the player."); sys.exit(2)
    # keep everything that is about to change, then change it
    gone = [f for f in have if f not in want and (HERE / f).exists()]; kept = [f for f in new if (HERE / f).exists()] + gone + ["manifest.json"]; sites = [p for p in state().get("after", {}) if (HERE / PLACES[p] / "site").exists()]
    shutil.rmtree(OLD, ignore_errors=True)
    for f in kept: (OLD / "files" / f).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(HERE / f, OLD / "files" / f)
    for p in sites: shutil.copytree(HERE / PLACES[p] / "site", OLD / "sites" / p)
    (OLD / "list.json").write_text(json.dumps({"version": manifest()["version"], "kept": kept, "added": [f for f in new if f not in kept], "sites": sites}))
    for f, b in new.items(): (HERE / f).parent.mkdir(parents=True, exist_ok=True); (HERE / f).write_bytes(b)
    for f in gone: (HERE / f).unlink()
    (HERE / "manifest.json").write_bytes(raw)
    for p, c in tests(state()["parts"]):
        try: r = subprocess.run(c, cwd=HERE / PLACES[p], capture_output=True, text=True); bad, said = r.returncode, (r.stdout + r.stderr)[-1500:]
        except OSError as e: bad, said = 1, str(e)
        if bad: put_back(); print(f"Version {v} was not kept, because {p} didn't pass here ({c[-1]}). Everything is back as it was.\n{said}"); sys.exit(1)
    built = list(state().get("after", {}))
    print(f"Version {v} is installed and tested." + (f" Rebuilt: {', '.join(built)}. Put each at the same address as before." if built else "") + " Read what changed in the README of each part, then tell the player what is new. If something is wrong, run update.py undo.")
def undo(a):
    if not (OLD / "list.json").exists(): sys.exit("There is no earlier version to go back to.")
    was, now = json.loads((OLD / "list.json").read_text())["version"], manifest()["version"]; put_back(); s = state(); s["skip"] = now; save(s); shutil.rmtree(OLD)
    print(f"Back to version {was}. Version {now} won't be offered again. Put the apps back at the same address.")
def skip(a): s = state(); s["skip"] = a[0]; save(s)

if __name__ == "__main__":
    c = {"setup": setup, "check": check, "get": get, "undo": undo, "skip": skip}.get(sys.argv[1] if len(sys.argv) > 1 else "")
    c(sys.argv[2:]) if c else print(__doc__)
