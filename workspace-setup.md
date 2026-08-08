# pd-fojo-v.4 workspace setup — umbrella superrepo

Chronicle of the work that produced `pd-fojo-v.4-share/`, an umbrella
superrepo that packages this multi-root workspace into a single clone
for collaborators.

## Goal

Give one artifact to other developers: `git clone <umbrella>` should be
sufficient for them to build, run, and mod the port. Owner of the
umbrella (single maintainer) handles subtree updates.

## Layout

Inside the umbrella:

```
pd-fojo-v.4-share/
├── .gitignore
├── README.md
├── subtrees.toml                     ← manifest: remote+branch per subtree
├── pd-fojo-v.4.0-basedir/            ← subtree (private)
├── pd-fojo/                          ← subtree
├── pd-fojo-n64/                      ← subtree
├── docker-caroll/                    ← subtree (private)
├── PD_AIO_March_2026/                ← plain files, isolated commit
├── mod-character-provenance.md       ← copied from workspace root
├── pd-texture-work-notes.md          ← copied from workspace root
└── pd-fojo-v.4.code-workspace        ← copied from workspace root
```

## Subtree manifest (`subtrees.toml`)

Canonical remote + branch for each imported subtree.

| Prefix | Remote | Branch |
|---|---|---|
| `pd-fojo-v.4.0-basedir/` | `https://github.com/cylonicboom/pd-friends-of-joanna-basedir-private` | `pd-fojo-v.4.0` |
| `pd-fojo/` | `https://github.com/cylonicboom/pd-friends-of-joanna` | `fojo` |
| `pd-fojo-n64/` | `https://github.com/cylonicboom/pd-friends-of-joanna` | `fojo-ailists` |
| `docker-caroll/` | `https://github.com/cylonicboom/docker-caroll-private.git` | `friends-of-joanna` |

All four added with `--squash`.

## Deliberately excluded

| Item | Reason |
|---|---|
| `basedir/` | Legacy short-name working copy, superseded by `pd-fojo-v.4.0-basedir/`. Ignored via `.gitignore`. |
| `pd-modloader/` | Kept as sibling checkout outside the umbrella. |
| `.vscode/` | Blocked by the user's global `~/.gitignore` (line 13). If wanted later: `git add -f .vscode/settings.json`. |
| `*.z64`, `*.pak`, `*.eeprom` | Not ours to redistribute. Collaborators must supply their own ROMs. |

## Access model

Subtrees are flattened at import — the umbrella contains actual file
contents, not pointers to source repos.

| Task | Who | Where |
|---|---|---|
| Read/edit code | anyone with umbrella access | umbrella clone |
| Pull upstream updates into umbrella | maintainer only | umbrella + creds for source repos |
| Push umbrella changes back upstream (optional) | maintainer only | umbrella + creds for source repos |
| Ordinary commits/PRs against umbrella | anyone with umbrella access | umbrella clone |

Collaborators need **zero** credentials for the four upstream remotes.

## Ongoing subtree maintenance

Prefer the [tools/sync.ps1](tools/sync.ps1) wrapper, which reads
[subtrees.toml](subtrees.toml) so you never have to type remote URLs or
branch names by hand. Run it from anywhere inside the umbrella; it
resolves paths relative to the repo root.

### `sync.ps1` usage

```powershell
tools/sync.ps1 list                                # show manifest (prefix / branch / remote)
tools/sync.ps1 status                              # show upstream HEAD (12-char) per subtree
tools/sync.ps1 pull  (-Prefix <name> | -All) [-Recurse]
tools/sync.ps1 push  (-Prefix <name> | -All) [-Recurse] [-Yes]
tools/sync.ps1 adopt  -Prefix <name>              [-Yes]
```

Notes:

- `<name>` is the bare `prefix` from `subtrees.toml` (e.g. `pd-fojo`,
  not `pd-fojo/`). For nested subtrees you may also pass the composed
  path (e.g. `docker-caroll/pdtools`); the bare name works too as long
  as it's unambiguous.
- `pull` refuses to run if the working tree is dirty — commit or stash
  first.
- `pull` always uses `--squash`.
- `push` prints the full plan then prompts for a `yes` confirmation;
  pass `-Yes` to skip the prompt in scripts.
- `status` does a `git ls-remote` per subtree and needs credentials for
  the private remotes.

Command defaults to `list` if none is given.

### Nested subtrees (`-Recurse`)

Some subtrees are themselves parents of further subtrees — currently
[docker-caroll/subtrees.toml](docker-caroll/subtrees.toml) declares
`pdtools`, flattened at `docker-caroll/pdtools/` in the umbrella.

`sync.ps1` detects nested manifests automatically by looking for a
`subtrees.toml` inside each subtree's prefix. It composes paths and
runs `git subtree` from the umbrella root against the full path (e.g.
`--prefix=docker-caroll/pdtools/`), so recursion needs no special git
setup.

By default `pull` and `push` operate only on the level you name —
`-Recurse` opts in to walking nested manifests:

| Command | Without `-Recurse` | With `-Recurse` |
|---|---|---|
| `list` / `status` | Always walks the full tree; nested entries are indented. | (same) |
| `pull -All` | Top-level entries only. | Full tree, parents pulled before children. |
| `pull -Prefix X` | Just X. | X plus all its descendants. |
| `push -All` | Top-level entries only. Warns about skipped nested prefixes. | Full tree, **innermost first** so each parent's upstream sees the fresh child snapshot. |
| `push -Prefix X` | Just X. Warns if X has descendants. | X's descendants first (innermost), then X. |

Ordering matters for push: if you edit files under
`docker-caroll/pdtools/` inside the umbrella and want them upstream,
running `push -Prefix docker-caroll -Recurse` pushes
`docker-caroll/pdtools` to the pdtools repo first, then
`docker-caroll` to its own repo (which now includes the same pdtools
snapshot). Without `-Recurse` you get a warning listing what would be
skipped.

### Adopting a nested subtree (one-time)

`git subtree` tracks each managed prefix by a `git-subtree-dir: <prefix>`
footer it writes into every squash/merge commit. When a nested subtree
arrives as *file content* inside a parent's squash (as `docker-caroll/pdtools`
does — it was subtree-added inside `docker-caroll`, not into the umbrella
directly), the umbrella has no such marker for the nested path, and
`git subtree pull` refuses with:

```
fatal: can't squash-merge: 'docker-caroll/pdtools' was never added.
```

`sync.ps1 pull` and `push` detect this and skip the offending entry with:

```
skipping docker-caroll/pdtools (pull): never subtree-added into the umbrella.
  run once: tools/sync.ps1 adopt -Prefix docker-caroll/pdtools
```

`adopt` is the one-time bootstrap. It:

1. `git rm -r <full-prefix>` and commits the removal.
2. `git subtree add --prefix=<full-prefix>/ <remote> <branch> --squash`,
   which creates the squash+merge commits carrying the proper marker.

Effect: ~3 new commits on the umbrella and (typically) a fast-forward of
the nested content to the upstream HEAD. After that, `sync.ps1 pull -Recurse`
and `push -Recurse` treat the nested prefix like any other subtree.

Requires a clean working tree; prompts for `yes` unless `-Yes` is passed.

### Raw git equivalents

If you'd rather drive git directly (or `sync.ps1` isn't available):

```sh
# pull an upstream component into the umbrella
git subtree pull --prefix=<prefix>/ <remote> <branch> --squash

# push umbrella changes back to a component's upstream (rare; owner only)
git subtree push --prefix=<prefix>/ <remote> <branch>
```

Values for `<prefix>/<remote>/<branch>` live in `subtrees.toml`.

## History

Umbrella commits, oldest → newest:

```
7fc6da7 Initial commit: README, gitignore, subtree manifest
e516e8b Squashed 'pd-fojo-v.4.0-basedir/' content from commit 5380c64
e0560af Merge commit '…' as 'pd-fojo-v.4.0-basedir'
2b24e4a Squashed 'pd-fojo/' content from commit e2944db6c
d9c2d44 Merge commit '…' as 'pd-fojo'
f928f51 Squashed 'pd-fojo-n64/' content from commit e778d0ef4
90c44df Merge commit '…' as 'pd-fojo-n64'
a0708dd Squashed 'docker-caroll/' content from commit eac1580cc
a60d66f Merge commit '…' as 'docker-caroll'        ← includes catherine→catherine rename
8c9a183 Add PD_AIO_March_2026 reference distribution
7bcb862 Add VS Code workspace file, editor settings, and workspace notes
```

10,785 files tracked at HEAD.
