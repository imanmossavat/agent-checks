# agent-checks

Three Claude Code skills and one small tool for working with many AI agents without believing everything they say.

**Start here: [docs/try-it.md](docs/try-it.md)** (a toy repo with a planted bug, three recipes, real outputs).

![/dig and /deepcheck in one picture](docs/dig-deepcheck.svg)

| Part | What it does |
|---|---|
| [skills/deepcheck](skills/deepcheck/SKILL.md) | Checks a claim, plan or fix made by another agent: questions fixed before the evidence is seen, provenance labels, rival explanations, one answer, the checker opens the 3-5 key items itself |
| [skills/dig](skills/dig/SKILL.md) | For a problem whose cause is unknown, before any fix is claimed: past fixes (if any) read as failed experiments, the change just before the symptom, dated evidence, a prediction scored later |
| [skills/sessions](skills/sessions/SKILL.md) | Answers questions about how you work with Claude Code (cost, prompts, steering, subagent share) from your own transcripts, with saved SQL |
| [sessreport/](docs/sessreport.md) | The tool behind /sessions: reads `~/.claude/projects/*/*.jsonl` into one local SQLite file. Python 3.9+ standard library only; optional labels through a local Ollama model |

Where the two checking skills come from, and what a month of use did and did not show: [docs/method.md](docs/method.md).

## Install
```bash
git clone https://github.com/imanmossavat/agent-checks.git ~/code/agent-checks
mkdir -p .claude/skills && cp -R ~/code/agent-checks/skills/{deepcheck,dig,sessions} .claude/skills/
```
A skill with the same name in `~/.claude/skills/` was loaded in preference to the repo's copy in our test; remove it, or
start Claude Code with `--setting-sources project,local`.

Then fill in the short **Settings** block at the top of each SKILL.md: where evidence lives in your repo, where checks are
logged, and what an agent must never do on its own. For /sessions, also follow [docs/sessreport.md](docs/sessreport.md).

Tests for the tool: `python3 -m unittest discover tests`.

## Status
Personal tools, shared as they are. /deepcheck and /dig were used on one project; the versions here are generalised from
them and have not been run elsewhere yet. sessreport was checked by hand on one project and run on three more.

## License
MIT, see [LICENSE](LICENSE).
