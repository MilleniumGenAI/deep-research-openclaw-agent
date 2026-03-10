# Deep Research for OpenClaw

`deep-researcher` is a structured OpenClaw sub-agent for multi-source research, claim verification, artifact-based runs, and validated Markdown/PDF delivery.

## ClawHub
This repository includes a ClawHub-ready wrapper skill at `clawhub/deep-research-openclaw-agent/`.

Use that folder as the publication entrypoint for ClawHub. The repository root remains the source package for:
- the `workspace-researcher` prompt pack;
- the local research runtime scripts;
- the Main -> Deep Research orchestration contract;
- the validation and finalization pipeline.

ClawHub publishes skills under platform-wide `MIT-0` terms. This repository is aligned to the same license to avoid packaging ambiguity between the source repository and the published skill.

## What This Project Includes
- A research-focused `workspace-researcher` prompt pack for OpenClaw.
- A bounded `plan -> scout -> harvest -> verify -> synthesize` workflow.
- Local scripts for run initialization, Tavily integration, source materialization, normalization, coverage expansion, report linting, validation, and finalization.
- A Main -> Deep Research handoff contract for OpenClaw.

## Intended Scope (v1)
Supported:
- deep research and evidence-based technical or market analysis;
- hybrid search with `web_search`, Tavily, and `web_fetch`;
- explicit claim verification, gaps, and conflicts;
- validated Markdown reports plus optional PDF delivery;
- honest `SUCCESS | PARTIAL | FAILURE` finalization.

Out of scope:
- generic shopping flows better handled by a dedicated shopping skill;
- long-running autonomous research loops without operator review;
- arbitrary external toolchains beyond OpenClaw's configured runtime.

## Requirements
- OpenClaw `2026.3.x` or later
- Python available on the host for the local helper scripts
- a configured `deep-researcher` agent in `openclaw.json`
- Tavily API access if you want the Tavily-backed path

## Quickstart
1. Copy `openclaw/workspace-researcher/` into your OpenClaw base directory, or point your agent config to that path.
2. Align your main-agent delegation with `openclaw/main-deep-research-skill.md`.
3. Register or update the `deep-researcher` agent in `openclaw.json` using `openclaw/agent-config.template.json` as a starting point.
4. Validate helper scripts:
   - `python -m py_compile openclaw/workspace-researcher/scripts/*.py`
5. Run one local run-state smoke test:
   - `python openclaw/workspace-researcher/scripts/init_research_run.py --workspace openclaw/workspace-researcher --topic "Smoke test" --language en --task-date 2026-03-10`
6. Run one report validator smoke test against a real or sample report once the agent is wired.

## Repository Layout
- `openclaw/workspace-researcher/` - prompt pack and runtime scripts for the sub-agent
- `openclaw/main-deep-research-skill.md` - Main-agent orchestration contract reference
- `clawhub/deep-research-openclaw-agent/` - publish root for ClawHub
- `docs/` - compatibility and known-limit notes

## Validation Before Publishing
Recommended checks before publishing changes:
- `python -m py_compile openclaw/workspace-researcher/scripts/*.py`
- `python openclaw/workspace-researcher/scripts/init_research_run.py --workspace openclaw/workspace-researcher --topic "Publish gate" --language en --task-date 2026-03-10`
- verify `clawhub/deep-research-openclaw-agent/SKILL.md` exists and has valid YAML frontmatter
- verify all skill links resolve to public GitHub URLs after the repository is published
- verify the skill does not mention private local state, hidden memory files, or conflicting license rules

## Known Limits
See `docs/known-limits.md`.

## Compatibility
See `docs/compatibility.md`.

## License
MIT-0
