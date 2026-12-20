# OneKeyBiome V1

> A biome generator mod for the NetEase edition of Minecraft (China Edition).
> **This is the first public release: V1.** Earlier internal test builds are not part of the version history.
> [中文自述](README.md)

> **⚠️ Public beta**: full in-game coverage across all devices and scenarios has not been completed. Undiscovered bugs, UI glitches, or logic edge cases may remain. Please open an Issue with logs if you hit one; do not treat this as a stable release.

Pick a biome in a JSON UI, mark an area, and generate its surface style or rewrite the biome type in place — in any world, including superflat. No `/locate` dependency, no copy-pasted templates, with undo and redo.

Built on the NetEase ModSDK (Python 2 scripts + JSON UI), as pure behavior-pack / resource-pack components with no third-party library dependency.

---

## Features

- **Biome browser**: built-in vanilla biome catalog (with Chinese names), Chinese/ID search, pinning, per-dimension filtering (Overworld / Nether / End), scrollable list, tap for details, long-press for a secondary menu
- **Nearest coordinate & teleport**: tapping a biome makes the server scan outward with `GetBiomeName` from the player position; a hit can be teleported to directly
- **Coordinate panel**: start/end XYZ, preset start to the player's current position, an auto-generated area when the end is left blank, direction (down/up/both) and thickness, and an on/off toggle for changing the biome type (off = visible decoration only)
- **Generation strategy**: rule-based automatic depth (scans block layers column by column, stopping at air/stone so caves are not filled), surface-only 3 layers, or fixed height; blank coordinates use the loaded-chunk bounding box; feathered edges; the world seed is used only for deterministic placement
- **Undo / redo**: multi-level undo and redo stacks restoring blocks, original biome names and ambience; world-changing buttons require a second tap within 3 seconds
- **Extras**: automatic wall around water biomes, End dimension changes biome data only, HUD position saved per world, HUD scaling to the canvas, native property animations (alpha / offset / size with out_cubic)
- **Official custom command** `/cxy`: accepts Chinese names, short names, `minecraft:` names and `~` relative coordinates, with tab completion
- **Hotkeys**: `Alt+S` open browser / `Alt+D` undo / `Alt+F` redo

---

## Layout

```
behavior_pack/
├── Scripts/                 server & client systems, UI, animation, rules, catalog, snapshot
├── entities/                 must exist (kept empty; no custom entities)
├── modconfigs/               biome catalog, extra biomes, rule filter config
├── netease_commands/        /cxy custom command definition
└── manifest.json
resource_pack/
├── ui/                      _ui_defs.json + four split screens (one JSON = one screen)
├── texts/zh_CN.lang          Chinese-only language file
├── modconfigs/               same config set as the behavior pack
└── manifest.json
LICENSE                      full GNU GPL v3 text
```

---

## Install

1. Unzip or clone the repo, then place `behavior_pack/` and `resource_pack/` as a whole into your NetEase Minecraft development workspace / add-on project
2. The two manifest UUIDs are already paired — **no need to change them**
3. Re-enter the world (UI definitions are read at load time)

Requires the ModSDK script environment and `min_engine_version` 1.21.0 or newer. Keep `behavior_pack/entities/` even though it is empty.

## Usage

- The HUD appears on world load: `Open Browser` / `Undo` / `Redo`; drag it by the handle, collapse and restore it
- Tap a biome to see its namespace and nearest coordinate, then teleport; long-press a row to pin it or open generation
- Fill start/end in the coordinate panel (or just use the current-position preset), pick direction and scope, then double-tap `Generate` within 3 seconds
- Or use the command directly:

```
/cxy pale_garden 0 0 0 5 3 12
/cxy minecraft:pale_garden 0 0 0 5 3 12 true
/cxy desert ~ ~ ~ ~10 ~ ~10 false
```

A trailing `true` also changes the biome type; leaving it out only places visible decoration.

Runtime logs carry a common prefix; filter `game.jsonl` by `Scripts/` stack lines when debugging. Status messages use the vanilla tip bar above the hotbar.

> The add-on itself is Chinese-only; only this README pair is bilingual.

---

## Acknowledgements

JSON UI structure and control-path debugging referenced [netease_mc-ui-skill](https://github.com/xiaobo121388/netease_mc-ui-skill) by xiaobo121388 (NetEase Minecraft UI notes compiled from the official developer guide and API docs).

It is **reference material only**; its author is neither a contributor nor a copyright holder of this add-on. No third-party library code is bundled.

---

## License

GNU General Public License v3.0. Full text in [LICENSE](LICENSE).

Copyright (C) 2026 hhhhdduh <hhhhdduh@outlook.com>
