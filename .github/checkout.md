# Checkout migration

Run this command from the top of an existing BobSim, BobLib or BobDocs
checkout before pulling. It uses uv to run the same standalone Python script
for all three repositories. Review the source before running it.

```sh
uv run --no-project --script https://raw.githubusercontent.com/BobDyn/BobSim/main/.github/scripts/bobdyn_migrate.py
```

With a current checkout, use `python3 .github/scripts/bobdyn_migrate.py`.
A machine with the standalone helper installed can use `bobdyn-migrate`.
Python 3.9 or newer and Git with `git switch` are required.

## What changes

- The command checks only the current branch. A current history needs no update.
- For a clean, previously published branch tracking the same name on the
  official GitHub origin, it fetches the replacement and verifies its ancestry.
  It moves the branch only if its tip matches a known published tip or is an
  ancestor of a known tip still present in its tracking ref. It updates a
  populated, clean, detached BobLib submodule to its new pin.
- Other branches, stashes and old objects remain local. Repeat after switching
  branches. Avoid pushing all branches, tags or mirrors from an old clone.
- After a migration, Git hooks check commits, merges, rebases and outgoing
  commits across linked worktrees. Existing custom hooks are preserved.
  To install guards on a fresh clone, run
  `python3 .github/scripts/bobdyn_migrate.py --install-hooks`.
  For a read-only check, use `--check`.

## If the command stops

Keep the original directory intact. Check `git status`, local branches and
stashes. Clone the official repository into a new directory with
`git clone --recurse-submodules` and the repository URL. Transfer only reviewed
changes onto a new branch. Check generated files, submodule references and
private data before committing. Do not merge the old history.

The required CI job checks reachable history, including second parents and
known withdrawn file versions. Local hooks can be bypassed. These checks
cannot detect every edited copy or prevent access to earlier clones.
