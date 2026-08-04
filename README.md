# pd-fojo-v.4-share

Umbrella superrepo for the pd-fojo-v.4 development workspace. One `git clone`
should give a collaborator everything they need to build and run the port and
its mods.

## Components

Each top-level directory (except this README, `PD_AIO_March_2026/`, and dotfiles)
is imported via `git subtree --squash`. The canonical remote + branch for each
subtree lives in [`subtrees.toml`](subtrees.toml).

Currently included:

- `pd-fojo-v.4.0-basedir/` — mods, textures, runtime data (private).
- `pd-fojo/` — Perfect Dark PC port fork.
- `pd-fojo-n64/` — Perfect Dark N64 decomp checkout.
- `docker-caroll/` — tooling (private).
- `PD_AIO_March_2026/` — reference distribution, committed as plain files
  (not a subtree). Committed in its own commit so it can be
  `git revert`ed later without disturbing anything else.

Deliberately **not** included:

- `basedir/` — legacy short-name working copy, superseded by
  `pd-fojo-v.4.0-basedir/`. Ignored via `.gitignore`.
- `pd-modloader/` — kept as a sibling checkout outside this repo.

## Working with subtrees

Sync a component with its upstream:

```sh
# read remote + branch from subtrees.toml
git subtree pull --prefix=pd-fojo/ \
    https://github.com/cylonicboom/pd-friends-of-joanna fojo --squash
```

Push local umbrella changes upstream (only where you have write access):

```sh
git subtree push --prefix=pd-fojo/ \
    https://github.com/cylonicboom/pd-friends-of-joanna fojo
```

## VS Code workspace

Open `pd-fojo-v.4.code-workspace` in VS Code. It uses a single folder (`.`)
so the workspace tree matches this repo's on-disk layout.

## ROMs / paks

`*.z64`, `*.pak`, `*.eeprom` are `.gitignore`d — they're not ours to
redistribute. Collaborators need to bring their own.
