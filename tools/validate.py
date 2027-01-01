#!/usr/bin/env python3
"""Checks every file of the repository by the rules of the app and of the two cores.

  python tools/validate.py              the files here
  python tools/validate.py --remote     also fetches every linked file and compares its size and SHA-256
"""
import collections
import json
import pathlib
import re
import subprocess
import sys
import urllib.request

sys.dont_write_bytecode = True
import formats

ROOT = pathlib.Path(__file__).resolve().parent.parent
TITLE_ID, PACK_ID, SHA = re.compile(r"[0-9A-F]{8}"), re.compile(r"[a-z0-9-]+"), re.compile(r"[0-9a-f]{64}")
LICENSES = {"MIT", "GPL-3.0-or-later"}
errors, counts = [], collections.Counter()


def check(ok, where, what):
    if not ok:
        errors.append(f"{where}: {what}")
    return ok


def text_of(path):
    data = path.read_bytes()
    check(b"\r" not in data and data.endswith(b"\n") and not data.startswith(b"\xef\xbb\xbf"), path, "needs LF line ends, a last one, and no BOM")
    return data.decode("utf-8")


def no_twins(pairs):
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError("a key is there twice")
    return found


def load(path):
    return json.loads(text_of(path), object_pairs_hook=no_twins)


def check_pack(path, key, confirmed):
    where = path.relative_to(ROOT).as_posix()
    pack = load(path)
    title_id = pack["identities"][0]["titleId"] if pack.get("identities") else ""
    check(pack.get("schemaVersion") == 2 and pack.get("platform") == key, where, "bad schemaVersion or platform")
    check(pack["id"] == path.stem and PACK_ID.fullmatch(pack["id"]), where, "id and file name differ")
    check(all(TITLE_ID.fullmatch(i["titleId"]) for i in pack["identities"]) and pack["identities"], where, "bad title id")
    check(pack["id"].startswith(title_id.lower() + "-"), where, "the id does not start with the title id")
    check(pack.get("title") and pack.get("sourceUrl", "").startswith("https://"), where, "no title or source")
    check(pack.get("license") in LICENSES, where, "no known licence")
    check(pack.get("blocks"), where, "no cheats")
    check(bool(pack.get("builds")) == confirmed, where, "the builds it is for must be known")
    ids, codes = set(), {}
    for block in pack["blocks"]:
        name = f"{where}: {block.get('title')!r}"
        check(re.fullmatch(r"[a-z0-9-]{1,80}", block["id"]) and block["id"] not in ids, name, "bad or repeated id")
        ids.add(block["id"])
        check(block.get("title") and block["title"].isprintable() and block.get("author"), name, "no title or author")
        check(block.get("category") in formats.CATEGORIES, name, "bad category")
        check(block["format"] == formats.XBOX_LINES and key == "xbox", name, "unknown format")
        code = tuple(block["lines"])
        check(code not in codes, name, f"the same code as {codes.get(code)!r}")
        codes[code] = block["title"]
        try:
            formats.check_code(block["lines"])
        except formats.FormatError as error:
            check(False, name, error)
        if confirmed:
            check(formats.build_checked(block["lines"]), name, "does not check the build of the game first")
        counts[f"{key if confirmed else 'unconfirmed'}: {block['category']}"] += 1
    counts[f"{key if confirmed else 'unconfirmed'}: packs"] += 1


def check_remote(entry):
    request = urllib.request.Request(entry["url"], headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=30) as answer:
        return answer.read(4 << 20)


def check_patches(key, remote):
    entries = load(ROOT / "platforms" / key / "patches.json")["entries"]
    check(len({e["id"] for e in entries}) == len(entries), key, "a patch id is there twice")
    by_build = collections.Counter()
    for e in entries:
        where = f"{key}/patches.json: {e['id']}"
        check(PACK_ID.fullmatch(e["id"]) and TITLE_ID.fullmatch(e["titleId"]) and e["title"], where, "bad id, title or title id")
        check(SHA.fullmatch(e["sha256"]) and 0 < e["sizeBytes"] <= 4 << 20, where, "bad hash or size")
        check(("path" in e) != ("url" in e), where, "needs a path or a url")
        if key == "xbox":
            counts["xbox: mods"] += 1
            check(re.fullmatch(r"mods/[0-9A-F]{8}\.\d+/[^/]+/mod\.txt", e["install"]), where, "bad place")
            continue
        check(e["hashes"] and all(re.fullmatch(r"[0-9A-F]{16}", h) for h in e["hashes"]), where, "bad module hash")
        check(formats.TOML_NAME.fullmatch(e["file"]) and e["patches"], where, "bad file name or no patches")
        side = "linked" if "url" in e else "hosted"
        counts[f"xbox360 {side}: files"] += 1
        for p in e["patches"]:
            check(p["category"] in formats.CATEGORIES and p["author"], where, "bad category or no author")
            counts[f"xbox360 {side}: {p['category']}"] += 1
        for h in e["hashes"]:
            by_build[e["titleId"], h, side] += 1
        if side == "linked":
            check(re.match(r"https://raw\.githubusercontent\.com/[\w./-]+/[0-9a-f]{40}/", e["url"]) and e["license"] is None, where, "not pinned to a commit")
            if remote:
                data = check_remote(e)
                import hashlib
                check(len(data) == e["sizeBytes"] and hashlib.sha256(data).hexdigest() == e["sha256"], where, "the linked file differs")
    counts[f"{key}: games with patches"] = len({e["titleId"] for e in entries})


def main():
    remote = "--remote" in sys.argv[1:]
    for key in formats.KEYS:
        home = ROOT / "platforms" / key
        for path in sorted((home / "packs").glob("*")):
            check_pack(path, key, True)
        for entry in load(home / "index.json")["entries"]:
            check(re.fullmatch(rf"platforms/{key}/packs/[a-z0-9-]+\.json", entry["path"]), key, "the app refuses the path " + entry["path"])
    for path in sorted((ROOT / "unconfirmed/xbox").glob("*")):
        check_pack(path, "xbox", False)
    for path in sorted((ROOT / "platforms/xbox/mods").glob("*/*/*")):
        try:
            check(path.name == "mod.txt" and re.fullmatch(r"[0-9A-F]{8}\.\d+", path.parts[-3]), path, "not at <title id>.<version>/<name>/mod.txt")
            formats.parse_mod(text_of(path))
        except formats.FormatError as error:
            check(False, path, error)
    for path in sorted((ROOT / "platforms/xbox360/patches").glob("*")):
        try:
            formats.parse_toml(path.name, text_of(path).encode("utf-8"))
        except (formats.FormatError, ValueError) as error:
            check(False, path, error)
    for key in formats.KEYS:
        check_patches(key, remote)
    # The indexes must be what the files give now.
    made = [ROOT / "platforms.json", *(ROOT / "platforms" / k / n for k in formats.KEYS for n in ("index.json", "patches.json"))]
    before = [p.read_bytes() for p in made]
    subprocess.run([sys.executable, str(ROOT / "tools/build_index.py")], check=True)
    for path, data in zip(made, before):
        check(path.read_bytes() == data, path.relative_to(ROOT), "was out of date (rebuilt now)")
    load(ROOT / "sources.json")
    for name, number in sorted(counts.items()):
        print(f"{number:6}  {name}")
    for error in errors:
        print("ERROR", error)
    print("FAILED" if errors else "OK")
    return bool(errors)


if __name__ == "__main__":
    sys.exit(main())
