# EmuCoreB Cheats

Cheats and game patches for [EmuCoreB](https://github.com/sashkinbro/EmuCoreB), the emulator of the original Xbox and the Xbox 360 for Android.

| Console | What | Games | Entries |
|---|---|---|---|
| Xbox | cheats for the cheat manager | 8 | 46 |
| Xbox | 60 and 120 fps patches, fixes | 17 | 23 |
| Xbox 360 | patches kept here | 6 | 18 |
| Xbox 360 | patches linked from Xenia Canary | 332 | 1811 |

## Files

```
platforms.json                         list of the consoles, read first
platforms/xbox/index.json              cheat packs of the Xbox
platforms/xbox/packs/<id>.json         one game: its cheats, authors, source, licence
platforms/xbox/patches.json            technical patches of the Xbox
platforms/xbox/mods/<title id>.<version>/<name>/mod.txt
platforms/xbox360/index.json           empty: the 360 has no live cheats yet
platforms/xbox360/patches.json         patch files of the 360, kept here and linked
platforms/xbox360/patches/*.patch.toml
unconfirmed/xbox/                      codes for an unknown build, not in any index
sources.json, NOTICE, LICENSES/        where everything comes from
tools/                                 index builder and validator
```

Each index gives the size and SHA-256 of every file. Every entry has a category: `cheat`, `debug` (menus of the developers) or `technical` (frame rate, resolution, effects, fixes).

## Xbox cheats

A cheat is a list of lines. The core runs all of them once a frame.

| Line | Meaning |
|---|---|
| `w8`, `w16`, `w32 <address> <value>` | write a number |
| `wf <address> <value>` | write a float |
| `if8`, `if16`, `if32`, `iff <address> <op> <value>` | do what follows only if it is true: `==` `!=` `<` `>` `<=` `>=`, or `&` for "these bits are set" |
| `else`, `end` | close a condition |
| `once` | run the cheat a single time |

`[0x005FE4B0]+0x88` reads a pointer and adds an offset, up to four times. Addresses are the game's own (virtual).

One game often has several builds, and an address of one build breaks another. So every cheat starts with a check of the build, in most cases the time in the header of the game's XBE:

```
if32 0x00010114 == 0x4158CC50
w8 0x001031EA 0x90
w8 0x001031EB 0x90
end
```

Status: every code was checked for its form, its build and its addresses. They have not all been played through in EmuCoreB yet: if one does nothing or breaks a game, open an issue with the number at `0x00010114`.

## Xbox 360 patches

These are `.patch.toml` files in the format of Xenia Canary. A patch fits one module of a game, named by its hash. It is applied when the game starts, and only with `is_enabled = true`.

## Add a cheat

1. Test it in the game, and find the build: the 32-bit number at `0x00010114`.
2. Add it to `platforms/xbox/packs/<title id>-<name>.json`, or make the file after one that is there. Name the author and the source. For the 360, add a file to `platforms/xbox360/patches`.
3. Run `python tools/build_index.py`, then `python tools/validate.py` (Python 3.11 or newer).
4. Open a pull request.

Only add what its author allows to share. Codes on physical addresses and encrypted Action Replay codes are not accepted: nobody can check where they write.

## Credits

Josh_7774 and LuC-iTA, aNdreyyy1338, Spook50, crazyriddler and xbased, icup321, bobber360, and the authors of the Xenia Canary patches. Sources and licences are in [NOTICE](NOTICE).
