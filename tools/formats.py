"""The formats of this repository, read by the rules of the two cores and of the app.

Python's standard library only (3.11 or newer, for tomllib).
"""
import re
import tomllib

KEYS = ("xbox", "xbox360")
CATEGORIES = ("cheat", "debug", "technical")
XBOX_LINES = "xbox-code-lines"
XBOX_MOD = "xbox-mod-txt"
X360_TOML = "xenia-patch-toml"

# ---------------------------------------------------------------- Xbox code lines

MAX_DEPTH, MAX_POINTERS = 8, 4
_NUMBER = re.compile(r"\s*([+-]?)\s*(0[xX][0-9a-fA-F]+|\d+)")
_COMPARE = re.compile(r"\s*(==|!=|<=|>=|<|>|&)")
_FLOAT = re.compile(r"\s*([+-]?\d+(?:\.\d+)?)")

# What the app lets through (CoreCheatCode.kt): narrower than the core.
_APP_NUMBER = r"(0x[0-9a-fA-F]{1,8}|-?\d{1,10})"
_APP_ADDRESS = r"[\[\]+\-0-9a-fA-FxX]{1,120}"
_APP_FLOAT = r"-?\d{1,10}(\.\d{1,10})?"
_APP_LINES = [re.compile(text) for text in (
    rf"w(8|16|32) {_APP_ADDRESS} {_APP_NUMBER}", rf"wf {_APP_ADDRESS} {_APP_FLOAT}",
    rf"if(8|16|32) {_APP_ADDRESS} (==|!=|<=|>=|<|>|&) {_APP_NUMBER}",
    rf"iff {_APP_ADDRESS} (==|!=|<=|>=|<|>) {_APP_FLOAT}", "else", "end", "once")]


class FormatError(ValueError):
    pass


def _number(text, at):
    m = _NUMBER.match(text, at)
    if not m:
        raise FormatError("bad number")
    value = int(m[2], 0) if m[2][:2].lower() == "0x" else int(m[2])
    if value > 0xFFFFFFFF:
        raise FormatError("number over 32 bits")
    return (-value if m[1] == "-" else value), m.end()


def _address(text, at):
    depth = 0
    at += len(text[at:]) - len(text[at:].lstrip())
    while text[at:at + 1] == "[":
        depth += 1
        at += 1
    if depth > MAX_POINTERS:
        raise FormatError("more than four pointers")
    base, at = _number(text, at)
    if base < 0:
        raise FormatError("negative address")
    offsets = []
    for _ in range(depth):
        if text[at:at + 1] != "]":
            raise FormatError("a pointer without its ]")
        at += 1
        offset = 0
        if text[at:at + 1] in ("+", "-"):
            offset, at = _number(text, at)
        offsets.append(offset)
    return base, offsets, at


def in_xbox_memory(address):
    """Where a game's own memory can be: its image and heap, or the window on the 64 MiB."""
    return 0x00010000 <= address < 0x08000000 or 0x80000000 <= address < 0x84000000


def parse_code_line(line):
    """One line as the core reads it: (kind, width, base, offsets, compare, value)."""
    word = line.split()[0].lower() if line.split() else ""
    if word in ("else", "end", "once"):
        if line.strip().lower() != word:
            raise FormatError("text after " + word)
        return word, 0, 0, [], "", 0
    m = re.fullmatch(r"(w|if)(8|16|32|f)", word)
    if not m:
        raise FormatError("unknown code")
    kind, size = m[1], m[2]
    width = 4 if size == "f" else int(size) // 8
    base, offsets, at = _address(line, line.lower().index(word) + len(word))
    compare = ""
    if kind == "if":
        c = _COMPARE.match(line, at)
        if not c or (size == "f" and c[1] == "&"):
            raise FormatError("bad comparison")
        compare, at = c[1], c.end()
    if size == "f":
        v = _FLOAT.match(line, at)
        if not v:
            raise FormatError("bad value")
        value, at = float(v[1]), v.end()
    else:
        value, at = _number(line, at)
        top = (1 << (8 * width)) - 1
        if value > top or value < -(top // 2 + 1):
            raise FormatError("the value does not fit")
    if line[at:].strip():
        raise FormatError("extra text")
    return kind, width, base, offsets, compare, value


def check_code(lines):
    """Raises FormatError unless the app lets the cheat through and the core takes every line."""
    depth = writes = 0
    for number, line in enumerate(lines, 1):
        try:
            if line != " ".join(line.split()) or not any(r.fullmatch(line) for r in _APP_LINES):
                raise FormatError("the app refuses it")
            kind, width, base, offsets, _, _ = parse_code_line(line)
            if kind in ("w", "if"):
                if not in_xbox_memory(base):
                    raise FormatError("address outside the console's memory")
                if offsets and base % 4:
                    raise FormatError("a pointer that is not aligned")
                if any(abs(o) > 0x100000 for o in offsets):
                    raise FormatError("offset over 1 MiB")
            if kind == "w":
                writes += 1
            elif kind == "if":
                depth += 1
                if depth > MAX_DEPTH:
                    raise FormatError("more than eight conditions inside each other")
            elif kind == "end":
                depth -= 1
            if depth < 0 or kind == "else" and not depth:
                raise FormatError("no condition to close")
        except FormatError as error:
            raise FormatError(f"line {number} ({line!r}): {error}") from None
    if depth:
        raise FormatError("a condition without its end")
    if not writes:
        raise FormatError("writes nothing")
    if sum(len(line) + 1 for line in lines) > 65536:
        raise FormatError("longer than the app allows")


def build_checked(lines):
    """True if the first condition compares something that tells one build of the game from another."""
    return bool(lines) and lines[0].startswith("if")


# ---------------------------------------------------------------- Xbox mod.txt

_PATCH = re.compile(r"(0x[0-9A-Fa-f]{1,8}):((?: [0-9A-Fa-f]{2})+)(?: ->((?: [0-9A-Fa-f]{2})+))?")


def parse_mod(text):
    """name, author, refresh, and the patches (file, address, old or None, new) of a mod.txt."""
    head, patches, section, seen = {}, [], None, {}
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            if not line.endswith("]"):
                raise FormatError(f"line {number}: bad section")
            section = line[1:-1].strip()
            continue
        if section is None:
            key, colon, value = line.partition(":")
            if not colon or not key.isalpha():
                raise FormatError(f"line {number}: bad header")
            head[key.lower()] = value.strip()
            continue
        m = _PATCH.fullmatch(line)
        if not m:
            raise FormatError(f"line {number}: bad patch")
        address = int(m[1], 16)
        old, new = bytes.fromhex(m[2]), bytes.fromhex(m[3]) if m[3] else None
        if new is None:
            old, new = None, old
        elif len(old) != len(new):
            raise FormatError(f"line {number}: old and new bytes differ in length")
        if not in_xbox_memory(address) or not in_xbox_memory(address + len(new) - 1):
            raise FormatError(f"line {number}: address outside the console's memory")
        for at in range(address, address + len(new)):
            if (section, at) in seen:
                raise FormatError(f"line {number}: 0x{at:08X} is also patched by line {seen[section, at]}")
            seen[section, at] = number
        patches.append((section, address, old, new))
    if not patches:
        raise FormatError("no patches")
    if not head.get("name") or not head.get("author"):
        raise FormatError("no name or author")
    return head, patches


# ---------------------------------------------------------------- Xbox 360 patch.toml

TOML_NAME = re.compile(r"[A-Fa-f0-9]{8}.*\.patch\.toml")     # the core opens no other file
_INTEGERS = {"be8": 1, "be16": 2, "be32": 4, "be64": 8}
_TYPES = (*_INTEGERS, "f32", "f64", "string", "u16string", "array")


def _patch_writes(patch, strict):
    writes = []
    for kind, entries in patch.items():
        if kind in ("name", "desc", "author", "is_enabled"):
            continue
        if kind not in _TYPES or not isinstance(entries, list):
            raise FormatError(f"unknown field {kind}")
        for entry in entries:
            if set(entry) != {"address", "value"}:
                raise FormatError(f"{kind}: needs address and value alone")
            address, value = entry["address"], entry["value"]
            if type(address) is not int:
                raise FormatError(f"{kind}: bad address")
            if kind in _INTEGERS:
                size = _INTEGERS[kind]
                # The core's TOML reader holds signed 64-bit integers.
                if type(value) is not int or not 0 <= value < min(1 << (8 * size), 1 << 63):
                    raise FormatError(f"{kind} at 0x{address:08x}: the value does not fit")
            elif kind in ("f32", "f64"):
                size = 4 if kind == "f32" else 8
                if type(value) not in (int, float):
                    raise FormatError(f"{kind} at 0x{address:08x}: not a number")
            else:
                if not isinstance(value, str) or not value:
                    raise FormatError(f"{kind} at 0x{address:08x}: not a text")
                if kind == "array":
                    digits = value.removeprefix("0x")
                    if not re.fullmatch(r"(?:[0-9A-Fa-f]{2})+", digits):
                        raise FormatError(f"array at 0x{address:08x}: not hex bytes")
                    size = len(digits) // 2
                else:
                    size = len(value.encode("utf-8" if kind == "string" else "utf-16-le"))
            # A module's image; heap and physical addresses are not there yet when patches go in.
            if not 0x82000000 <= address or not address + size <= 0xA0000000:
                raise FormatError(f"{kind}: 0x{address:08x} is outside a module's image")
            writes.append((address, size))
    if not writes:
        raise FormatError("writes nothing")
    writes.sort()
    for (a, n), (b, _) in zip(writes, writes[1:]):
        if strict and a + n > b:
            raise FormatError(f"0x{b:08x} is written twice")
    return writes


def parse_toml(name, data, strict=True):
    """title, titleId, hashes and the patches ({name, author}) of a .patch.toml.

    Files of other repositories may lack an author or write a place twice (strict=False): the core takes both."""
    if not TOML_NAME.fullmatch(name):
        raise FormatError("the core opens only <title id>....patch.toml")
    root = tomllib.loads(data.decode("utf-8"))
    title, title_id, hashes = root.get("title_name"), root.get("title_id"), root.get("hash")
    hashes = [hashes] if isinstance(hashes, str) else hashes
    if not title or not isinstance(title_id, str) or not re.fullmatch(r"[0-9A-F]{8}", title_id):
        raise FormatError("bad title_name or title_id")
    if not hashes or any(not re.fullmatch(r"[0-9A-F]{16}", h) for h in hashes) or len(set(hashes)) != len(hashes):
        raise FormatError("bad hash")
    patches = []
    for patch in root.get("patch", []):
        try:
            if not patch.get("name") or strict and not patch.get("author") or patch.get("is_enabled") is not False:
                raise FormatError("needs a name, an author and is_enabled = false")
            patches.append({"name": patch["name"], "author": patch.get("author") or "unknown",
                            "writes": _patch_writes(patch, strict)})
        except FormatError as error:
            raise FormatError(f"patch {patch.get('name')!r}: {error}") from None
    if not patches:
        raise FormatError("no patches")
    return {"title": title, "titleId": title_id, "hashes": hashes, "patches": patches}


# Names in the public patch files follow a habit, so the kind is told from them.
_CHEAT = re.compile(
    r"unlimited|infinite(?! loop)|invincib|god ?mode$|^god$|bottomless|one hit kills|never (get hit|decrease)|no reload|"
    r"no fall damage|nobody can die|unlock(?!(?:ed)? fps)|unlocker|enable cheats menu|sv_cheats|gold multiplier|"
    r"^experience x|^skill points x|super speed|game speed x|money|cheats are active|use cheats|no wait time|"
    r"disable trail timer|add 9 balls|freeze demo timer|disable demo boundaries|skip quiz timer|"
    r"max acquired parts|extended build range|custom vehicles|black edition content|combo limit|can now be selected|"
    r"cutscene-only|unused kokoro|all stages available|random stage select|all character select icons|"
    r"enable moves in hub|enable mp actions|gta iv wanted|\$0 on spend|^access |kazooie fire breath|"
    r"replace blue eggs|uncapped .*egg shots|jurassic|toggle crouch", re.I)
_DEBUG = re.compile(
    r"debug|dev menu|dev mode|developer|showdevlevelload|show location|^-dev$|^-console$|dbgprint|enable logging|"
    r"bounding box|engine statistics|mp_waitingforplayers|r_drawentities|wireframe", re.I)


def category_of(name):
    if _CHEAT.search(name):
        return "cheat"
    return "debug" if _DEBUG.search(name) else "technical"
