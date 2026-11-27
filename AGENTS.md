# Agent Guidelines — DriveBase

> **Primary Configuration Reference:**
> All AI agents (Claude, Cursor, Codex, Gemini, etc.) working on this repository must consult [**`GEMINI.md`**](./GEMINI.md) for full project context, architectural guidelines, mandatory coding rules, and resource mapping.

Please see:
- [**`GEMINI.md`**](./GEMINI.md) — Master repository entrypoint, tech stack overview, domain rules, and skill routing.
- [**`.agentrules`**](./.agentrules) — Mandatory agent laws, tenant isolation requirements, and coding standards.
- **Deploy warning:** Pushing to `master` deploys to production (`.github/workflows/deploy.yml`, including server migrations), and pushing a `v*` tag publishes a desktop release. Never commit or push unless the user asks.
- [**`.agents/developer_guide.md`**](./.agents/developer_guide.md) — Detailed technical stack and component architecture.
- [**`.agents/idea.md`**](./.agents/idea.md) — Product vision, user personas, and Access-like UX benchmarks.
- [**`PROJECT_MAP.md`**](./PROJECT_MAP.md) — File-level map of the codebase.

---

<!-- gitnexus:start -->
# GitNexus — Code Intelligence

This project is indexed by GitNexus as **drivebase** (4449 symbols, 7598 relationships, 118 execution flows). Use the GitNexus MCP tools to understand code, assess impact, and navigate safely.

> If any GitNexus tool warns the index is stale, run `npx gitnexus analyze --index-only` in terminal first.

## Tri-Engine Dispatch & Always Do

> **Follow the Triad Dispatch Rule:** Use **CodeGraph** (`codegraph_explore`) for routine implementation, source viewing, and localized bug fixes. Use **GitNexus** (`gitnexus_impact`) for refactoring shared symbols, database models, and critical service interfaces. Use **Graphify** for macro architecture and package dependency audits.

- **MUST run impact analysis before modifying shared/core symbols.** Before modifying a shared model, base class, or widely used service function, run `gitnexus_impact({target: "symbolName", direction: "upstream"})` and report the blast radius (direct callers, affected processes, risk level) to the user. (Omit for isolated UI styling/CSS or local leaf components).
- **MUST run `gitnexus_detect_changes()` before committing** to verify your changes only affect expected symbols and execution flows.
- **MUST warn the user** if impact analysis returns HIGH or CRITICAL risk before proceeding with edits.
- When exploring unfamiliar code, use `gitnexus_query({query: "concept"})` to find execution flows instead of grepping. It returns process-grouped results ranked by relevance.
- When you need full context on a specific symbol — callers, callees, which execution flows it participates in — use `gitnexus_context({name: "symbolName"})`.

## Mandatory Bookend Sync Protocol
Whenever using an intelligence tool:
1. **Before Querying:** Run the tool's update command (`codegraph sync`, `npx gitnexus analyze --index-only`, or `python -m graphify update .`) and wait for it to finish before inspecting the graph. Never use a stale index.
2. **After Finishing Task:** Re-run the update command after completing code edits so the knowledge graph is fully up-to-date for testing and future tasks.

## Never Do

- NEVER edit a shared model, base class, or widely used function without first running `gitnexus_impact` on it.
- NEVER ignore HIGH or CRITICAL risk warnings from impact analysis.
- NEVER rename symbols with find-and-replace — use `gitnexus_rename` which understands the call graph.
- NEVER commit changes without running `gitnexus_detect_changes()` to check affected scope.

## Resources

| Resource | Use for |
|---|---|
| `gitnexus://repo/drivebase/context` | Codebase overview, check index freshness |
| `gitnexus://repo/drivebase/clusters` | All functional areas |
| `gitnexus://repo/drivebase/processes` | All execution flows |
| `gitnexus://repo/drivebase/process/{name}` | Step-by-step execution trace |

## CLI

| Task | Read this skill file |
|---|---|
| Understand architecture / "How does X work?" | `.claude/skills/gitnexus/gitnexus-exploring/SKILL.md` |
| Blast radius / "What breaks if I change X?" | `.claude/skills/gitnexus/gitnexus-impact-analysis/SKILL.md` |
| Trace bugs / "Why is X failing?" | `.claude/skills/gitnexus/gitnexus-debugging/SKILL.md` |
| Rename / extract / split / refactor | `.claude/skills/gitnexus/gitnexus-refactoring/SKILL.md` |
| Tools, resources, schema reference | `.claude/skills/gitnexus/gitnexus-guide/SKILL.md` |
| Index, status, clean, wiki CLI commands | `.claude/skills/gitnexus/gitnexus-cli/SKILL.md` |

<!-- gitnexus:end -->
