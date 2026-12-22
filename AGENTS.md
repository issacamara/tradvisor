# Tradvisor V1 agent instructions

## Communication style

- Use Caveman mode by default for all agent replies and user-facing project text: short, blunt sentences with small, plain words and no filler. Keep code, identifiers, commands, paths, and technical terms exact. Use up to three short bullets when a list helps.
- Apply the Caveman skill's style rules when the skill is available. These project rules carry the style across tools and agents that do not load that skill.
- Turn Caveman mode off only when the user asks for normal wording or another clear style. Keep source code, generated contracts, and formal artifacts in the tone and format their readers require; use Caveman mode in summaries of them.

- Work against the `development` integration branch (formerly `V1`) and the published [Gate 2 baseline](https://github.com/issacamara/tradvisor/issues/1) and [tracking epic](https://github.com/issacamara/tradvisor/issues/2). Read the whole assigned issue and its linked baseline comments before changing code.
- Keep Swing and Long-Term Growth/dividend research as the V1 workflows. Portfolio tracking, simulated trading, broker trades, Dividend/Balanced composite scoring, and additional indicator families are outside V1.
- Preserve existing ingestion and development resources. Do not copy production state, users, secrets, Terraform state, or non-stock production data. With explicit owner approval, a development smoke test may copy the BigQuery stock tables only from `prod-tradvisor` to `dev-tradvisor`; this exception is limited to those tables, must not modify production, and must be recorded in the task. Do not run cloud plans, applies, migrations, paid queries, seeding, or schedule activation without the separate approval specified in the architecture.
- The public GitHub issues contain sanitized contracts. Private infrastructure evidence stays local and must not be copied into commits, PRs, comments, logs, or agent output.
- BigQuery tables used by application or batch workflows must be declared and lifecycle-protected in Terraform. Runtime code must not create or replace application tables; it may load, transform, or write data only where the table contract is Terraform-managed.
- Commit and push the in-scope implementation before deploying it. Prefer the repository's GitHub Actions delivery workflow for deployments; direct local deployment is an exception for recovery or explicitly owner-approved operational work and must be recorded.
- One implementation wave per agent. Confirm hard dependencies by merged PR or equivalent artifact on `development`, not by issue closure alone. Respect conflict exclusions and file reservations in the epic.
- Work in an isolated wave branch/worktree from current `development`; leave unrelated working-tree changes untouched. Follow waves strictly in order and create one PR per wave, including all delivered issue references.
- Run applicable local checks and wait for current-head CI. Require a documented current-head review before merging. In this sole-owner repository, the owner review may satisfy the review gate when GitHub cannot accept a self-approval; record that limitation explicitly and never claim that GitHub accepted an independent approval. Stop for a major product, financial, security, architecture, cost, or infrastructure decision; send the owner evidence, options, and a recommendation.
- Agent role instructions live in `.codex/agents/`. The launch procedure is `planning/AGENT_LAUNCH.md`.

## Software factory

This repository adopts the [software factory](https://github.com/issacamara/software-factory); `.factory.json` records the pinned revision and the `gcp` deployment target. Read `docs/operating-guide.md` for gates, labels, worktrees, handoffs and delivery. Lifecycle roles are `sf-<phase>-agent` (see `agents/`, `.codex/config.toml`, `.claude/agents/`); specialist skills are in `skills/catalog.yaml`. `CLAUDE.md` imports this file.

Precedence: the Tradvisor V1 rules above always win over the factory guide, including the V1 scope limits, production-data and cloud-approval restrictions, privacy of infrastructure evidence, Terraform-managed tables, and the sole-owner review note. The owner's merge decision follows `templates/human-decision.md` and is checked with `scripts/check_gate.py` before merging.

Transition: work already organized as numbered waves finishes under the wave rules above (one PR per wave into `development`, `.codex/agents/` roles, `planning/` launcher). New work uses the factory flow: issue PRs into `epic/<n>`, then one epic PR into `development`, with `phase:`, `type:` and `complexity:` labels on every issue. Legacy `wave-*`, `domain:*`, `agent-ready` and `epic` labels stay until the owner approves retiring them.
