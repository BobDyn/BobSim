# Skills

Each folder contains a `SKILL.md` with steps and checks for a repeatable task.
The procedures use existing scripts and make targets.

| Skill | Task |
| --- | --- |
| [shark-import](shark-import/SKILL.md) | Import Lotus SHARK suspension geometry into `vehicle.yml` and verify the vertical datum |
| [regression-baseline-refresh](regression-baseline-refresh/SKILL.md) | Regenerate and review the baseline after an intentional physics or model change |

Agents load skills from `.claude/skills/` and `.agents/skills/`. Those folders
hold generated stubs that point here. After you add, rename or change the
frontmatter of a skill, run `python3 common/skills_sync.py` and commit the
result. `make test` fails if the stubs are out of date. Each `SKILL.md` starts
with `name` (the folder name) and `description` (what it does and when to use
it). Agents choose a skill by its description.

For individual commands, see [workflows](../workflows.md) or `make help`.
