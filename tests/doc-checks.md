# Documentation checks

Run `python3 bobsim/build/docs_check.py` from the repository root.
The check reads tracked Markdown and reports:

- a relative link to a file that does not exist,
- a repo path in backticks that matches no file or folder,
- a `make <target>` in code that matches no makefile target.

To keep false alarms low, it skips paths with placeholders (`<name>`, `*`,
`{a,b}`), paths that `.gitignore` covers (run outputs), bare folder names
such as `overlays/`, and paths inside a submodule. A path given from inside a
package, such as `pipeline/generator.py`, passes if some file ends with it.

If a doc names a missing path on purpose, for example an old path in a
migration table, add a glob for it to `.docs-check-ignore` at the repo root,
with a comment that says why. A `doc: <glob>` line skips whole files. A `make <glob>` line allows a `make`
target that no makefile here defines.

## Skills

Each procedure lives in a single `.agents/skills/<name>/SKILL.md` file.
Link it from the [developer index](../bobsim/README.md). The documentation tests in
`make test` check the skill name, description, instructions and index link.
