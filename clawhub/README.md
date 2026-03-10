# ClawHub Packaging

This repository publishes to ClawHub through the skill folder:

- `clawhub/deep-research-openclaw-agent/`

## Target
- Skill name: `Deep Research for OpenClaw`
- Skill slug: `deep-research-openclaw-agent`
- Current version: `0.1.0`

## Publish Root
Use `clawhub/deep-research-openclaw-agent/` as the publish root when running:

```bash
clawhub publish clawhub/deep-research-openclaw-agent --slug deep-research-openclaw-agent --name "Deep Research for OpenClaw" --version 0.1.0 --tags latest --changelog "Initial ClawHub release."
```

## Checklist
- `VERSION` matches the skill version.
- `SKILL.md` has valid YAML frontmatter.
- The skill points to the public GitHub repository and avoids conflicting per-skill license terms.
- `metadata.openclaw.requires` reflects the actual OpenClaw runtime and helper-script dependencies.
- The installation flow relies on public repository paths and OpenClaw runtime docs, not on private local state.
- `python -m py_compile openclaw/workspace-researcher/scripts/*.py`
- `python openclaw/workspace-researcher/scripts/init_research_run.py --workspace openclaw/workspace-researcher --topic "Publish gate" --language en --task-date 2026-03-10`
- one validator smoke pass after the agent is wired into OpenClaw

## Expected Result
After publication, ClawHub users should be able to discover the skill, open `SKILL.md`, and follow a compact OpenClaw-specific integration flow that links back to this repository for the full prompt pack and runtime scripts.
