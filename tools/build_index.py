#!/usr/bin/env python3
"""Rebuilds every index from the files of the repository.

  python tools/build_index.py                      after adding or changing a file here
  python tools/build_index.py --linked <folder>    also reads a clone of the linked Xbox 360 collection again

The clone must stand at the commit sources.json gives for it.
"""
import argparse
import hashlib
import json
import pathlib
import re
import subprocess
import sys
import urllib.parse

sys.dont_write_bytecode = True
import formats

ROOT = pathlib.Path(__file__).resolve().parent.parent


def digest(data):
    return {"sha256": hashlib.sha256(data).hexdigest(), "sizeBytes": len(data)}


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def dump(head, name, entries):
    """Compact JSON with an entry a line: small to load, and a change shows as one line."""
    opening = json.dumps(head, ensure_ascii=False, separators=(",", ":"))[:-1]
    rows = ",\n".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")) for e in entries)
    return (f'{opening},"{name}":[' + (f"\n{rows}\n" if rows else "") + "]}\n").encode("utf-8")


def packs(key):
    for path in sorted((ROOT / "platforms" / key / "packs").glob("*.json")):
        data = path.read_bytes()
        pack = json.loads(data)
        categories = [block["category"] for block in pack["blocks"]]
        yield {"id": pack["id"], "title": pack["title"], "path": path.relative_to(ROOT).as_posix(), **digest(data),
               "blockCount": len(pack["blocks"]), "formats": sorted({b["format"] for b in pack["blocks"]}),
               "identities": pack["identities"], "categories": {c: categories.count(c) for c in formats.CATEGORIES if c in categories},
               "license": pack["license"]}


def mods():
    base = ROOT / "platforms/xbox/mods"
    titles = json.loads((base / "titles.json").read_text("utf-8"))
    source = next(s for s in json.loads((ROOT / "sources.json").read_text("utf-8"))["sources"] if s["name"] == "xbased")
    for path in sorted(base.glob("*/*/mod.txt")):
        data = path.read_bytes()
        head, patches = formats.parse_mod(data.decode("utf-8"))
        game, mod = path.parts[-3:-1]
        title_id, version = game.split(".")
        yield {"id": slug(f"{game}-{mod}"), "title": titles[title_id], "titleId": title_id, "version": int(version),
               "name": head["name"], "author": head["author"], "category": "technical", "format": formats.XBOX_MOD,
               "path": path.relative_to(ROOT).as_posix(), "install": f"mods/{game}/{mod}/mod.txt", "option": mod,
               **digest(data), "writes": len(patches), "license": source["license"],
               "sourceUrl": f'{source["url"]}/blob/{source["commit"]}/mods/' + urllib.parse.quote(f"{game}/{mod}/mod.txt")}


def toml_entry(name, data, strict):
    parsed = formats.parse_toml(name, data, strict)
    return {"id": slug(name.removesuffix(".patch.toml")), "title": parsed["title"], "titleId": parsed["titleId"],
            "hashes": parsed["hashes"], "format": formats.X360_TOML, "file": name, **digest(data),
            "patches": [{"category": formats.category_of(p["name"]), "author": p["author"]} for p in parsed["patches"]]}


def hosted():
    for path in sorted((ROOT / "platforms/xbox360/patches").glob("*.patch.toml")):
        entry = toml_entry(path.name, path.read_bytes(), True)
        yield {**entry, "path": path.relative_to(ROOT).as_posix(), "license": "MIT"}


def linked(folder):
    source = next(s for s in json.loads((ROOT / "sources.json").read_text("utf-8"))["sources"] if s["use"] == "linked")
    commit = subprocess.run(["git", "-C", str(folder), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    if commit != source["commit"]:
        sys.exit(f"{folder} stands at {commit}, sources.json names {source['commit']}")
    raw = source["url"].replace("https://github.com/", "https://raw.githubusercontent.com/")
    names = subprocess.run(["git", "-C", str(folder), "ls-tree", "-z", "--name-only", "HEAD", "patches/"],
                           capture_output=True, check=True).stdout.decode("utf-8").split("\0")
    for path in sorted(n for n in names if n):
        # From git itself: the files of a working tree may have other line ends.
        data = subprocess.run(["git", "-C", str(folder), "cat-file", "blob", f"HEAD:{path}"], capture_output=True, check=True).stdout
        entry = toml_entry(path.removeprefix("patches/"), data, False)
        yield {**entry, "url": f"{raw}/{commit}/" + urllib.parse.quote(path), "license": None}


def unique(entries):
    seen = set()
    for entry in entries:
        if entry["id"] in seen or len(entry["id"]) < 10:
            entry["id"] += "-" + entry["sha256"][:8]
        seen.add(entry["id"])
    return sorted(entries, key=lambda e: (e["titleId"], e["id"]))


def main():
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument("--linked", type=pathlib.Path)
    folder = options.parse_args().linked
    platforms = []
    for key in formats.KEYS:
        home = ROOT / "platforms" / key
        index = dump({"schemaVersion": 2, "platform": key}, "entries", packs(key))
        (home / "index.json").write_bytes(index)
        if key == "xbox":
            entries = list(mods())
        else:
            old = home / "patches.json"
            kept = [e for e in json.loads(old.read_bytes())["entries"] if "url" in e] if old.exists() else []
            entries = [*hosted(), *(linked(folder) if folder else kept)]
        patches = dump({"schemaVersion": 1, "platform": key}, "entries", unique(entries))
        (home / "patches.json").write_bytes(patches)
        platforms.append({"id": key, "path": f"platforms/{key}/index.json", **digest(index),
                          "patches": {"path": f"platforms/{key}/patches.json", **digest(patches)}})
    (ROOT / "platforms.json").write_bytes(dump({"schemaVersion": 2}, "platforms", platforms))


if __name__ == "__main__":
    main()
