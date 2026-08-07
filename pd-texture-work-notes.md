# PD Texture Work Notes

## Summary

Work done to fix broken character textures (brosnan, moore, natalya_elf) in the
`perfect-dark-foj` / pd-modloader mod system.

Root cause: the texmap/filetable entries were keyed to texconfig `ptr_raw` values
instead of the actual runtime GDL texture IDs. These are completely different numbers.

---

## Background: Texture ID System

- **Vanilla IDs**: `< 0xDAF` (i.e. < 3503, `NUM_TEXTURES`)
- **Mod-range IDs**: `>= 0xDAF`
- The **texmap** (`*_texmap.json`) translates original/local IDs → freshly
  allocated mod-range IDs at filetable build time
- Models with **baked direct mod-range IDs** in their GDL bypass the texmap
  entirely and use those IDs as-is at runtime

### texconfig `ptr_raw` vs GDL runtime IDs

These are **not the same thing** and this caused the bug:

| Term | What it is |
|------|------------|
| `texconfig.ptr_raw` | Offset/pointer into the ROM texture bank; exposed by old `pdheadedit inspect` |
| **GDL runtime texture ID** | ID embedded in `G_NOOP` (0xC0) commands in the model's display list: `w1 & 0xfff` (t0), `(w1 >> 12) & 0xfff` (t1 for subcmd==1) |

The texmap and `.bin` files **must** be keyed to the GDL runtime IDs, not `ptr_raw`.

### How textures load at runtime (modTextureLoad, port/src/mod.c)

When `g_TexModNum >= 0`:
1. Looks up `<id>.bin` (or `<prefix>_<id>.bin`) in the mod's filetable
2. Does reverse texmap lookup for port-range IDs
3. Falls back to loose-file load

### modeldefRemapGdlTexnums (src/game/modeldef.c)

Iterates GDL commands on mod-owned models; remaps texture IDs via the texmap so
port-range bins load correctly. For modIdx==2 models, diagnostic dump logging was
added — **remove/guard before production release**.

---

## What Was Broken

### Brosnan / Moore

The old `mod_aio_characters` filetable had 9 texture entries keyed to
**texconfig `ptr_raw` values**:
- Brosnan: `0x055d`–`0x098f`
- Moore: `0x0d31`–`0x0d44`

These IDs don't match what the model's GDL uses at runtime, so the mod loader
never found the replacement bins.

### Natalya elf

Bins for several direct mod-range IDs (`0x0daf`, `0x0db3`–`0x0dbd`) were absent
from the active mod textures directory.

---

## Actual GDL Runtime Texture IDs (discovered via pdheadedit)

| Model | File | GDL runtime IDs |
|-------|------|-----------------|
| Brosnan head | `CheadbrosnanZ` | `0x0c33, 0x0c34, 0x0c37, 0x0c46, 0x0c47` |
| Moore head | `CheadmooreZ` | `0x0c4f, 0x0c5d, 0x0c5e, 0x0c5f` |
| Natalya elf body (direct) | `Cnatalya_elfZ` | `0x0daf, 0x0db3–0x0dbd` (12 IDs) |
| Natalya elf body (port-range) | `Cnatalya_elfZ` | `0x0eb5, 0x0eb8–0x0eba` (4 IDs) |
| Natalya xmas body (direct) | `Cnatalya_xmasZ` | `0x0daf, 0x0db4–0x0dba, 0x0dbd` |

---

## Fixes Applied

### 1. pdheadedit — Added `gdl_texture_ids` field

File: `tools/docker-caroll/lib/pdheadedit/pdheadedit.c`

Added helper functions `collect_ids_from_gdl()`, `collect_model_gdl_texture_ids()`,
`add_unique_u16()`, `cmp_u16()`. The `inspect` command JSON now includes:

```json
"gdl_texture_ids": [
  {"id": 3123, "hex": "0x0c33"},
  {"id": 3124, "hex": "0x0c34"},
  ...
]
```

These are the actual runtime IDs from the model's opaque/translucent GDL
`G_NOOP` commands, sorted ascending, deduplicated. Previously only `ptr_raw`
was visible (which is the wrong thing to key bins against).

Binary rebuilt at same path: `tools/docker-caroll/lib/pdheadedit/pdheadedit`

### 2. mod_aio_characters — Rebuilt filetable

File: `.../perfect-dark-foj/mod_aio_characters_filetable.json`

Old 9 entries removed. Rebuilt with 25 texture entries keyed to actual GDL IDs:

| Character | IDs | Count |
|-----------|-----|-------|
| Brosnan | `0x0c33, 0x0c34, 0x0c37, 0x0c46, 0x0c47` | 5 |
| Moore | `0x0c4f, 0x0c5d, 0x0c5e, 0x0c5f` | 4 |
| Natalya elf (direct baked) | `0x0daf, 0x0db3, 0x0db4, 0x0db5, 0x0db6, 0x0db7, 0x0db8, 0x0db9, 0x0dba, 0x0dbb, 0x0dbc, 0x0dbd` | 12 |
| Natalya elf (port-range via texmap) | `0x0eb5, 0x0eb8, 0x0eb9, 0x0eba` | 4 |

All entries: `type: texture`, `prefix: cs only`, path `textures/<hex_id>.bin`.

Texmap (`mod_aio_characters_texmap.json`) rebuilt by `pdt build-mod-filetable`.

### 3. Texture bins installed

25 `.bin` files copied from `PD_AIO_March_2026/mod_gex/textures/` into:
`~/Library/Application Support/pd-modloader/mods/mod_aio_characters/textures/`

`filetable.dat` rebuilt (28 entries: 3 model files + 25 textures).

---

## Outstanding Issues

### Natalya xmas / elf ID collision

`Cnatalya_xmasZ` (mod_gex_characters) and `Cnatalya_elfZ` (mod_aio_characters)
share baked direct mod-range IDs:

- Collision set: `0x0daf, 0x0db4–0x0dba, 0x0dbd`

Both models have these IDs **baked into their GDL bytes**. When both mods are
active, the last mod to load wins for each shared ID — whichever one loses gets
wrong textures.

The texmap system **cannot** fix this automatically because there is no
original/vanilla ID to translate — both models are already using mod-range IDs.

### Architectural Gap

| What texmap solves | What texmap does NOT solve |
|--------------------|---------------------------|
| Original/vanilla ID → allocated mod-range ID | Two mods already using the same baked mod-range ID |

**Future fix approach (not implemented):**

1. Scan all active models' GDLs for direct mod-range IDs (>= 0xDAF)
2. Build a cross-mod ID usage map; detect overlaps
3. Auto-assign a non-overlapping ID range for each conflicting model
4. Rewrite the model binary GDL bytes in-place to use the new IDs
5. Update associated bin filenames and filetable entries
6. Could live in `pdt build-mod-filetable` or a new `pdt resolve-tex-collisions`

---

## Build Instructions

**Do NOT use `pdt build-port`** — it `chdir`s to `$PD = perfect-dark`
(branch `port-net`) and builds the wrong binary. See also: pdt CWD bug notes.

**Correct build:**

```bash
cd /Users/kara/src/pd/friends-of-joanna/pd-fojo-modloader/perfect-dark-foj
cmake --build build --target pd -j8
# output: build/pd.arm64
```

---

## Key Paths

| Item | Path |
|------|------|
| Port source (foj) | `~/src/pd/friends-of-joanna/pd-fojo-modloader/perfect-dark-foj/` |
| pdheadedit source | `~/src/pd/tools/docker-caroll/lib/pdheadedit/pdheadedit.c` |
| pdheadedit binary | `~/src/pd/tools/docker-caroll/lib/pdheadedit/pdheadedit` |
| mod_aio_characters filetable | `.../perfect-dark-foj/mod_aio_characters_filetable.json` |
| Active mods dir | `~/Library/Application Support/pd-modloader/mods/` |
| App support data | `~/Library/Application Support/pd-modloader/` |
| Non-ROM-mounting archive | `~/src/pd/friends-of-joanna/archive/pd-modloader-nonmounted/` |

---

## Repo Memory Notes

- `pdt-cwd-bug.md`: pdt chdir bug and correct build commands
- `pdt-vanilla-filetable-overlay.md`: vanilla filetable overlay notes
- `cs-character-preview-extended-heads.md`: extended heads preview notes
