# Docker-Caroll
A gaggle of scripts inside a docker container that just wants to help you build `perfect-dark` and `gepdexplorer`

## Setup

The `pd` wrapper itself has no dependencies beyond docker, git, and a recent python version.

Dependencies for this project and perfect-dark will be downloaded and contained within the docker image.


``` bash
git clone git@gitlab.com:NeonNyan/docker-caroll.git ~/src/docker-caroll
cd ~/src/docker-caroll
make # build the docker image
echo 'export PATH="$HOME/src/docker-caroll:$PATH"' >> ~/.profile

```
### required environment variables

``` bash
# Perfect Dark tools
export PATH=$PATH:${HOME}/src/docker-caroll/bin
export PATH="$PATH:$HOME/src/pdtools/bin"


# decomp. docker-caroll uses this too.
export PD="$HOME/src/perfect-dark"
# decomp.
export PDTOOLS="$HOME/src/pdtools"
# docker-caroll
export MOUSEINJECTOR=${HOME}/src/MouseInjectorPlugin
# decomp: many tools claim this is optional but ymmv
export ROMID="ntsc-final"

# docker-caroll: psake scripts
export PDPSAKE=${HOME}/src/docker-caroll/scripts/psake
# docker-caroll:gepd installation root
export GEPD="${HOME}/.local/opt/1964"
# docker-caroll: location of latest gepd zip cache
export GEPD_ZIP="${HOME}/Downloads/1964_GEPD_Edition.zip"
# docker-caroll: location to place gepd bundles and fresh roms
export GEPD_ARCHIVE="${HOME}/.local/var/docker-caroll/archive"
# docker-caroll: location to install gepd bundle
export GEPD_TARGET="${HOME}/.local/opt/1964_mod"
# GameID of GEPD steam installation
# follow graslu00's guide to set this up: 
# https://www.youtube.com/watch?v=-Wq0NQNfk1M&t=5s
export GEPD_STEAM_GAMEID="1234567890"
export PD_CONTAINER_MANAGER=podman
```

## Usage

### N64 build pipeline (docker/psake)

The following commands orchestrate N64 ROM builds and related artifacts via PowerShell psake tasks inside a containerized environment:

``` bash
cd ~/src/perfect-dark
pd make extract
pd make -j rom

# drop into shell mounted into PD (N64 build environment)
pd bash

# N64 build defaults to --tasklist make-perfectdark
pd psake

# N64 build: perfect-dark + mouseinjector + GEPD bundle (no rom in archive)
pd psake --tasklist make-gepdbundle

# N64 build: GEPD bundle from an arbitrary worktree
PD=~/src/perfect-dark-experimental pd psake --tasklist make-gepdbundle
```

### N64 psake tasks

- `clean-perfectdark` — Clean N64 Perfect Dark build artifacts
- `make-perfectdark` — Build N64 Perfect Dark ROM
- `clean-mouseinjector` — Clean MouseInjector build
- `make-mouseinjector` — Build MouseInjector plugin for GEPD (Windows DLL)
- `make-gepdbundle` — Build N64 ROM + MouseInjector and bundle with 1964GEPD emulator



## building a custom MouseInjector bundle

The MouseInjectorPlugin is a Windows Dll purpose-built for, and bundled with, the [1964GEPD emulator for Goldeneye / Perfect Dark](https://github.com/Graslu/1964GEPD).

[My fork](https://gitlab.com/NeonNyan/mouseinjectorplugin) adds some tweaks to the makefile such that it will build from linux. Thus, with a properly configured setup we can do this:

``` bash
# build a speedrun build of the mouseinjector
SPEEDRUN_BUILD=1 pd psake --tasklist clean-mouseinjector,make-mouseinjector

# build a vanilla build of the mouseinjector, but in a different worktree
MOUSEINJECTOR=~/src/mouseinjector-experimental pd psake --tasklist clean-mouseinjector,make-mouseinjector
```

However, copying the dll to 1964 each time is inefficient and keeping track of iterations is a nightmare. The psake task `make-gepdbundle` exists to make this easier:
- requires a build of perfect-dark and mouseinjector
- Keeps a pristine zip of the latest GEPD bundle
- Extracts a copy, injects ini tweaks and our mouseinjector, repackages, and archives along with your old rom builds
- Cleans and reinstalls a sandbox GEPD installation that's always pointed at your most recent perfect-dark build

Note that the MouseInjector is setup for my particular keyboard and may bindings may not work as you expect.

## using psake outside of docker
This project's Dockerfile can be used as a reference implementation for building on a non-container.

Take care to also set `*_HOST` duplicate versions of path-like `docker-caroll` / `perfect-dark` - related environment variables (except SSH_AUTH)

## project-local config: `.pdt.toml`

`pdt` walks up from the current directory looking for a `.pdt.toml`
(or `.pdt.json`) file, falling back to `~/.config/pdt.toml`. Anything
in the file's `[env]` section is merged into the environment as a
**fallback**: real environment variables always win.

This means you can drop a checked-in (or per-machine) config next to
your perfect-dark worktree instead of maintaining a long shell-export
preamble.

```toml
# ~/src/pd/perfect-dark-foj/.pdt.toml
[env]
PD          = "/Users/catherine/src/pd/perfect-dark-foj"
PDTOOLS     = "/Users/catherine/src/pd/pdtools"
PD_MODDIR   = "/Users/catherine/Library/Application Support/perfectdark-friends-of-joanna/mods"
ROMID       = "ntsc-final"

[remote-build]
remote      = "linuxbox"
remote_path = "/home/catherine/build/foj-n64"
jobs        = 12
ssh_opts    = ["-o", "ControlPath=~/.ssh/cm-%r@%h:%p"]
```

`pdt` only loads the file if it finds one — there is no requirement
to use it. Verbosity flags: `pdt -v` (info), `pdt -vv` (debug),
`pdt -q` (errors only). All log output goes to stderr; stdout is
reserved for command payloads.

## N64 build pipeline: Remote N64 builds via `pdt build-n64-remote`

For N64 ROM builds, the macOS dev box requires a remote Linux box with the IDO toolchain installed. The `build-n64-remote` subcommand orchestrates the complete N64 pipeline: rsync worktree → remote ssh N64 build → tar artifacts → rsync back to host:

```sh
# one-shot, all flags on the CLI
pdt build-n64-remote \
  --remote linuxbox \
  --remote-path /home/catherine/build/foj-n64 \
  --source ~/src/pd/perfect-dark-foj-n64 \
  --out ~/build-output \
  --jobs 12

# or, with .pdt.toml [remote-build] populated:
pdt build-n64-remote --tag $(date -u +%Y%m%d)
```

Useful flags:
- `--dry-run` — print the four argv lists without executing.
- `--no-rsync-back` — leave the tarball on the remote, fetch later.
- `--tag` — explicit tag for the artifact filename (default: UTC ts).
- `--ssh-opt OPT` — repeatable extra `ssh` argv tokens.

> **Footgun:** `argparse` treats `-o` as a flag, so `--ssh-opt -o`
> won't parse. Use `--ssh-opt=-o --ssh-opt=ControlPath=…`, **or**
> (recommended) drop your options into `~/.ssh/config` for the host
> and skip `--ssh-opt` entirely. The same applies when wiring
> `ssh_opts = [...]` in `.pdt.toml` — each token is its own list
> entry, so `["-o", "ControlPath=..."]` works as expected.

The build target on the remote is whatever `pdt psake --tasklist
<TASKLIST>` does in that worktree (default: `foj`); if your remote
psake task is named something else, pass `--tasklist NAME`.

## filetable management: `pdt gendat` / `pdt merge-filetables` / `pdt build-mod-filetable`

The `pdt` tool includes subcommands for managing Perfect Dark file tables (binary `.dat` metadata and JSON manifests). Common operations:

### Generate binary filetable from JSON
```sh
# Converts an existing filetable.json to binary filetable.dat
pdt gendat <input.json> <output.dat> [--rom-search-dir <dir>]

# Example: you have a merged manifest, need the .dat
pdt gendat filetable.json archive/filetable.dat
```

### Merge multiple mod filetables into a release
```sh
# Scans workspace for mod_xxx_filetable.json, merges and assigns sequential IDs
pdt merge-filetables [workspace_root] \
  [--mods-root <dir>] \
  [--mod-order mod1,mod2,...] \
  [--output <dir>]

# Example: combine mod_fojo_filetable.json and mod_aio_filetable.json into a release
pdt merge-filetables . --output ./archive

# With explicit mod order:
pdt merge-filetables . --mod-order mod_fojo,mod_aio --output ./archive
```

Outputs both `filetable.json` (human-readable) and `filetable.dat` (binary, engine-ready).

### Build per-mod filetable fragment
```sh
# Allocates local file IDs for a single mod (replaces → vanilla ID, new files → 2018+)
# Persists texture ID mappings in <mod-name>_texmap.json for rebuild stability
pdt build-mod-filetable <mod-name> \
  [--workspace <dir>] \
  [--output <dir>] \
  [--vanilla-tex-count <N>]

# Example: build a standalone mod release
pdt build-mod-filetable mod_custom --workspace . --output ./mod_custom/
```

### Generate filetable JSON from ROM
```sh
# Introspects a ROM to extract vanilla file metadata
pdt genjson <output.json>

# Example: dump vanilla file list as reference
pdt genjson vanilla_files.json
```

**⚠️ Important:** Do not run `--help` with these subcommands. Some may execute instead of showing help and could cause unintended side effects. Refer to the inline usage strings in the command output if needed.

## Container utilities: `pdt bash` / `pdt psake` (N64 build pipeline)

These commands operate on the **N64 build pipeline** inside the containerized build environment.

### Interactive shell in container
```sh
# Drop into bash inside the docker-caroll container with all N64 build mounts/env configured
pdt bash
```

Useful for interactive N64 builds, debugging, or one-off commands inside the N64 build environment.

### N64 build orchestration with PowerShell psake
```sh
# Run default N64 tasklist (make-perfectdark)
pdt psake

# Explicit N64 tasklist
pdt psake --tasklist make-perfectdark,make-mouseinjector

# Pass custom properties to N64 build
pdt psake --tasklist make-perfectdark --properties "SPEEDRUN_BUILD=1"

# Chained N64 tasks
pdt psake --tasklist clean-perfectdark,make-perfectdark
```

N64-specific tasks (from `scripts/psake/psakefile.ps1`):
- `clean-perfectdark` — Wipe N64 Perfect Dark build artifacts
- `make-perfectdark` — Build N64 Perfect Dark ROM
- `clean-mouseinjector` — Clean MouseInjector build
- `make-mouseinjector` — Build MouseInjector plugin for GEPD (Windows DLL)
- `make-gepdbundle` — Build and bundle 1964GEPD with MouseInjector and latest N64 ROM

Psake tasks support environment-driven customization (see `.pdt.toml` `[env]` section for N64 build defaults).

## ROM introspection and analysis: `pdt rom`

The `pdt rom` command dispatches to leylinelib's ROM driver for file extraction, segment inspection, and ROM manipulation. Subcommands:

```sh
# List all files in vanilla ROM with sizes and offsets
pdt rom files [--simple]

# Extract a file by ID or name
pdt rom extract <file-name-or-id> <output-path>

# Show detailed segment metadata
pdt rom segments

# Get info about ROM structure
pdt rom info
```

Example:
```sh
# Find file IDs for all vanilla files
pdt rom files --simple | head -20

# Extract a specific file
pdt rom extract "arch_main.bin" ./output/
```

**Attribution:** ROM parsing and file extraction primitives adapted from Ryan Dwyer's Perfect Dark tools (filetable parsing, segment offsets, ROMPath wrapper).

## Texture utilities: `pdt tex2png` / `pdt png2tex` / `pdt tex-scan`

Perfect Dark textures use N64-native formats. These tools convert between binary and PNG:

### Decode binary texture → PNG
```sh
pdt tex2png <input.bin> <output.png>

# Example: convert an extracted texture
pdt tex2png texture_data.bin preview.png
```

### Encode PNG → binary texture
```sh
pdt png2tex <input.png> <output.bin> [--format FORMAT]

# Supported formats: rgba32, rgba16, rgb24, ia16, ia8, ia4, i8, i4,
#                   ci8/rgba_ci8, ci4/rgba_ci4, ia_ci8, ia_ci4

# Example: auto-detect format from image
pdt png2tex mytext.png texture.bin

# Explicit format (faster, avoids auto-detection overhead)
pdt png2tex character_head.png char.bin --format rgba16
```

### Extract all textures from ROM or directory
```sh
# Scan ROM and export all embedded textures as PNGs
pdt tex-scan <rom.z64> [-o output_dir]

# Or scan a directory of .bin texture files
pdt tex-scan ./textures_in/ -o ./textures_out/
```

**Attribution:** Texture codec and format handling derived from Raf's Perfect Dark Blender project and Ryan Dwyer's texture-extractor scripts. ROM-parsing primitives adapted from Ryan Dwyer's Perfect Dark tools.

## Text data utilities: `pdt text`

Extract and repack Perfect Dark text strings (dialogue, menus, etc.):

```sh
# Extract text strings from binary to plaintext
pdt text extract <input.bin> <output.txt>

# Pack modified text strings back to binary
pdt text build <input.txt> <output.bin>
```

Example workflow:
```sh
pdt text extract original.bin strings.txt
# Edit strings.txt as needed...
pdt text build strings.txt modified.bin
```

## PC Port builds: `pdt build-port`

Compile the Perfect Dark PC port via CMake (requires native build tools, not containerized):

```sh
pdt build-port [--clean] [--i386] [--debug] [-j JOBS]

# Full clean rebuild with debug symbols
pdt build-port --clean --debug -j 8

# 32-bit i686 build
pdt build-port --i386

# Release build with optimization
pdt build-port -j $(nproc)
```

Flags:
- `--clean` — Wipe build dir and regenerate CMake files
- `--i386` — Target 32-bit i686 (adds `-m32` flags)
- `--debug` — Debug build with DPRINT enabled
- `-j JOBS` — Parallel build jobs (default: CPU count)

## Mod deployment: `pdt deploy-mod`

Deploy a built mod tarball into a local Perfect Dark installation:

```sh
pdt deploy-mod [--from TARBALL] [--tarball-glob PATTERN] \
               [--install-dir DIR] [--clean]
```

Reads defaults from `.pdt.toml`'s `[deploy]` section (if present). Example config:

```toml
[deploy]
install_dir = "~/Library/Application Support/perfectdark-friends-of-joanna/v0.3"
clean = false

[[deploy.artifacts]]
tarball_path = "./build/mod_fojo.tar.gz"
dest_subdir = "."
```

Then simply:
```sh
pdt deploy-mod
```

Flags:
- `--from TARBALL` — Explicit tarball to deploy
- `--tarball-glob PATTERN` — Deploy matching tarballs (e.g., `build/*.tar.gz`)
- `--install-dir DIR` — Target install directory (default: from config)
- `--clean` — Remove existing mods before deploying

