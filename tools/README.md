# Tools

Repo maintenance scripts. They use only the standard library, so they run on
the host without the container.

| Script | What it does |
| --- | --- |
| `docs_check.py` | Fails when a Markdown doc names a path, a link or a `make` target that does not exist. |
| `skills_sync.py` | Writes the agent skill stubs in `.claude/skills/` and `.agents/skills/` from `docs/skills/<name>/SKILL.md`. |

`make test` runs both as checks, in
[`tests/test_docs_check.py`](../tests/test_docs_check.py).

## Docs check

```bash
python3 tools/docs_check.py
```

Docs drift when code moves, because nothing fails. BobDocs described the
pre-October `_3_StandardSim` layout for two months after it was removed. This
check makes that kind of drift fail the PR that causes it.

It reads every Markdown file that git tracks and reports:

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

The same script runs in BobLib and lhre. Keep the copies the same.

## Skill stubs

```bash
python3 tools/skills_sync.py          # write the stubs
python3 tools/skills_sync.py --check  # what the test runs
```

Agents do not search the repo for skills. They load them from fixed folders:
Claude Code from `.claude/skills/`, Codex and Gemini CLI from
`.agents/skills/`. The script copies each skill's frontmatter into a stub in
both folders and points the stub at the real file. Do not edit the stubs by
hand. The script is a copy of lhre's
[skill sync script](https://github.com/LonghornRacingElectric/lhre/blob/main/tools/skills/sync.py).
