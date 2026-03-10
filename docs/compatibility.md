# Compatibility

## Tested Target
- OpenClaw 2026.3.x
- Windows host with Python available for helper scripts

## Runtime Expectations
- The `deep-researcher` workspace lives under the OpenClaw base directory.
- The Main agent delegates through the deep-research skill contract.
- Optional Tavily integration uses `TAVILY_API_KEY` from process env or `.env`.

## Notes
- ClawHub distributes the wrapper skill; the repository contains the full prompt pack and runtime scripts.
- The repository keeps its own root license. ClawHub publication follows platform MIT-0 terms.
