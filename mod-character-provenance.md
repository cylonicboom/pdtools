# mod_aio_characters & mod_gex_characters — Content Provenance

Catalog of what each character mod in `pd-fojo-v.4.0-basedir/data/mods/` provides
and where each asset comes from (GEX ROM extraction vs. AIO loose distribution).

Generated from:
- `pd-fojo-v.4.0-basedir/data/mods/mod_aio_characters/mod_aio_characters_filetable.json`
- `pd-fojo-v.4.0-basedir/data/mods/mod_gex_characters/mod_gex_characters_filetable.json`

Sources referenced:
- **ROM**: `pd-fojo-v.4.0-basedir/gex.z64` (GoldenEye X, 33,554,432 bytes)
- **AIO loose**: `~/Downloads/PD_AIO_March_2026/` (AIO March 2026 distribution)

---

## Summary

| Mod | Model files | Textures | ROM-sourced | Loose-sourced |
|-----|-------------|----------|-------------|---------------|
| `mod_aio_characters` | 3 | 25 | 0 files / 0 textures | 3 files / 25 textures |
| `mod_gex_characters` | 184 | 613 | 158 files / 523 textures | 26 files / 90 textures |

---

## mod_aio_characters

- `modVersion`: 1.0
- `description`: "AIO-derived character trio: Brosnan head, Moore head, Natalya Elf body. Models and textures sourced from AIO March 2026 mod_gex."
- `author`: "AIO (Jonaeru/Atari-Dude), adapted for pd-modloader"
- `romSources`: `[]` (empty — no ROM extraction)

### Model files (all loose)

| Name | Kind | Source | Notes |
|------|------|--------|-------|
| `CheadbrosnanZ` | head | AIO loose | Brosnan Bond head |
| `CheadmooreZ` | head | AIO loose | Moore Bond head |
| `Cnatalya_elfZ` | body | AIO loose | Natalya "Elf" body; direct mod-range texture IDs baked into GDL |

### Textures (25 loose `.bin` files, all `cs only`)

| ID range | Owner | Count |
|----------|-------|-------|
| `0x0c33`, `0x0c34`, `0x0c37`, `0x0c46`, `0x0c47` | Brosnan head | 5 |
| `0x0c4f`, `0x0c5d`, `0x0c5e`, `0x0c5f` | Moore head | 4 |
| `0x0daf`, `0x0db3`–`0x0dbd` | Natalya-elf body (direct baked IDs) | 12 |
| `0x0eb5`, `0x0eb8`–`0x0eba` | Natalya-elf body (port-range via texmap) | 4 |

---

## mod_gex_characters

- `modVersion`: 0.1
- `description`: "GoldenEye character heads, bodies, and hands sourced from the gex.z64 ROM. Generated from the gex audit (159 models, paired with the loose-leaf mod_gex distribution)."
- `author`: "pd-modloader audit (gex.z64 by Wreck/Paradox/TimEh)"
- `romSources[0]`:
  - `id`: `gex`
  - `filename`: `gex.z64`
  - `displayName`: `GoldenEye X`
  - `expectedSize`: `33554432`
  - `textures.tlistOffset`: `0x01e77400`
  - `textures.tlistCount`: `3503`
  - `textures.texdataOffset`: `0x01b449a2`

### Model files — 184 total

| Kind | From `gex.z64` (ROM) | Loose (AIO) | Total |
|------|----------------------|-------------|-------|
| heads | 72 | 8 | 80 |
| bodies | 57 | 10 | 67 |
| hands | 29 | 8 | 37 |
| **total** | **158** | **26** | **184** |

- **ROM entries** use `"source": { "rom": "gex", "lookup": "byName", "alias": "<gex slot name>" }` (or `"lookup": "byId"`). At build time the entry is extracted from `gex.z64` and written into the mod's `filetable.dat`. Example: `CheadalanZ` ← ROM slot `CheaddavecZ`.
- **Loose entries** use `"path": "files/<name>"` — the file physically lives in `mod_gex_characters/files/`.

### Loose model files (26)

| Kind | Files |
|------|-------|
| heads (8) | `CheadbrosnanZ`, `Cheadbrosnan2Z`, `CheadmooreZ`, `CheaddonkeyZ`, `CheadgaloreZ`, `CheadmrkaneZ`, `CheadparisZ`, `CheadsogunZ` |
| bodies (10) | `CbondalpsZ`, `CbondranchZ`, `Ccarroll2Z`, `Ccarroll3Z`, `CgaloreplaneZ`, `CgaloreranchZ`, `Cnatalya_elfZ`, `Cnatalya_xmasZ`, `Cskedar2Z`, `CsoguntronZ` |
| hands (8) | `Ghand_blue_suitZ`, `Ghand_bondalpsZ`, `Ghand_bondranchZ`, `Ghand_bondwhiteZ`, `Ghand_bondZ`, `Ghand_carollZ`, `Ghand_skedarZ`, `Ghand_soguntronZ` |

`files/` also contains `.bak` siblings for `CheadbrosnanZ` and `CheadmooreZ` (28 items on disk = 26 active + 2 backups).

### Textures — 613 total

| Origin | Count | Mechanism |
|--------|-------|-----------|
| Extracted from `gex.z64` (ROM) | 523 | `"source": { "rom": "gex", "lookup": "byId", "id": "0x…" }` |
| Loose (`.bin` in `textures/`) | 90 | Physical file at `textures/<hex>.bin` |

The 90 loose textures cover the ID ranges owned by the loose models — mod-range IDs (`0x0daf`–`0x0dbd`, `0x0dea`, `0x0e1a`–`0x0e1d`, `0x0ead`–`0x0eb0`, `0x0fa5`–…) that `gex.z64` does not provide.

---

## One-line takeaways

- `mod_aio_characters` = 3 loose models + 25 loose textures, 100% AIO-derived, no ROM sourcing.
- `mod_gex_characters` = 158 ROM-extracted models + 26 loose models + 523 ROM-extracted textures + 90 loose textures, with ROM `gex.z64` as primary source and AIO loose files filling the gaps.
