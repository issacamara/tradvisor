# Backend operational logging intake v1

**Classification** — Engineering improvement. Backend maintainers need fewer layers around routine operational logs. Operators need the sanitized JSON events required by the [Gate 2 baseline](https://github.com/issacamara/tradvisor/issues/1).

**Scope** — Use Python `logging.Logger` directly. Replace the event model, logger wrapper, formatter subclass and publication adapters with shared setup, validation and rendering functions. Cover the API, authentication, admin commands, daily job and publication control callers. Keep existing event names, outcomes, field bounds, UTC timestamps and protection against leaking free-form messages or provider error text. No UI, financial rule, data or deployment change is requested.

**Monitoring contract to confirm in architecture** — `backend/observability/events.py` currently emits top-level JSON fields. `terraform/monitoring.tf` reads `jsonPayload.tradvisor.*` for failure counts and publication metrics, including latency. This is a source-level mismatch. Live impact has not been verified. Establish the intended payload before implementation and verify representative records against the checked-in filters. Any contract correction needs an explicit architecture decision before coding.

**Source versions** — Tradvisor `development` at `10d3b9d28c221057108d660aa58c8efb70b6247b`. Software factory at `a2c4ee03447e92e7fc6889d498d4fdf5e18df62d`.

**Skill matches and gaps** — Select `factory-test-strategy-design` from `skills/test-strategy-design/SKILL.md` at the pinned factory revision for architecture. Use approved requirements and the checked-in log consumers to design JSON compatibility, sensitive-data rejection and entry-point regression checks. Standard Python logging and existing backend tests cover the implementation capabilities. No blocking skill gap found.

**Routing** — Business requirements, UI applicability review, then architecture and orchestration. Confirm the delivery lane once the monitoring contract is settled.

**Human decision** — Approved by the repository owner in Codex, as recorded on [#470](https://github.com/issacamara/tradvisor/issues/470#issuecomment-7991838634).
