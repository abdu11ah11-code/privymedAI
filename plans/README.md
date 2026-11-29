# Plans: ideas and upgrades

The parking lot for improvement ideas. Nothing here is a commitment until it is picked up.

## How it works

1. **Capture.** Add an idea to [`IDEAS.md`](IDEAS.md), even one line ("what if the app could …"). You can also say it in chat and it gets written up here.
2. **Shape.** When an idea is picked, it gets a short plan file in this folder (`plans/NNN-short-name.md`) using the template below: what, why, how to measure success, risks, effort.
3. **Build.** It then goes through the project workflow: PLAN → IMPLEMENT → TEST → independent REVIEW → DOCUMENT → COMMIT → PUSH. Results go in `docs/EXPERIMENTS.md` as usual.
4. **Close.** Set the idea's status in `IDEAS.md` to DONE (with the commit), DROPPED (with the reason), or LATER.

## Rules that still apply to every upgrade

- **Synthetic data only.** No real patient data, ever.
- **Test sets stay frozen.** Any idea that needs tuning is tuned on dev, and the test split is scored once, at Milestone 8 or a declared re-run.
- **No invented numbers.** Every claim comes from a committed script.

## Plan template

```markdown
# NNN — <name>

- Status: PLANNED | IN PROGRESS | DONE | DROPPED
- Idea from: <who / when>

## What
## Why (what problem it solves, for whom)
## How we'll know it worked (metric / test / demo)
## Approach (steps)
## Risks and what could go wrong
## Effort (sessions) and what it needs from the owner
```
