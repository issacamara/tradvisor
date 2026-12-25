# Tradvisor V1 Architecture

**Status:** Active V1 architecture

**Engineering amendment:** TF-1, approved 2026-10-12 and incorporated 2026-10-14. R1–R7 define the target design; implementation and compliance verification remain pending.

## Scope

Tradvisor V1 is a read-only BRVM research application with two equal workflows:

- **Swing:** daily technical entry research for the listed equity universe.
- **Long-Term:** Growth ranking, company evidence, and dividend facts where the source coverage supports them.

The product publishes research, explanations, and evidence. It does not maintain portfolios, accept orders, execute transactions, track cash or positions, or connect to a broker.

## System Design

```mermaid
flowchart LR
  Sources[BRVM and RichBourse sources] --> Ingestion[Reused ingestion functions]
  Ingestion --> BQ[BigQuery stocks dataset]
  Ingestion -->|shares import wrote rows| Analysis[Existing analytical publication job]
  BQ --> Analysis
  Analysis --> Serving[Firestore published batches]
  Serving --> API[Cloud Run FastAPI]
  API --> Web[Firebase Hosting static Next.js app]
  Auth[Firebase Authentication and allowlist] --> API
```

## Approved Direct Scheduler-to-Workflow Amendment

The owner approved direct Cloud Scheduler invocation of Cloud Workflows on
2026-10-20. Each managed Scheduler job creates an execution of its named
ingestion workflow through the Workflows Executions API using the existing
least-privilege service identity. Scheduler acceptance confirms that an
execution was created; Workflow execution state remains the authoritative
completion and failure signal.

This is the target architecture amendment, not a claim about the currently
deployed state. The deployed state remains unchanged until the reviewed
implementation, CI, Terraform plan, development proof, and separate
operational approvals are complete.

```mermaid
flowchart LR
  Scheduler[Cloud Scheduler] -->|OAuth: executions.create| Workflow[Cloud Workflow]
  Workflow --> Functions[Ordered ingestion Cloud Functions]
  Functions --> GCS[GCS evidence and archives]
  Functions --> BQ[BigQuery stocks dataset]
```

Cloud Tasks queues and the internal Cloud Run workflow-dispatcher are not part
of the target scheduled-ingestion path. Their retirement is an implementation
task, subject to dependency verification and the normal reviewed Terraform
delivery process. Existing ingestion workflow definitions, schedules, GCS and
BigQuery contracts, and the import-driven analytical refresh remain in place.

Operational monitoring must distinguish a Scheduler delivery failure from a
Workflow execution failure. Before retiring queue-based serialization, the
implementation must verify that each workflow's maximum execution duration is
within its next scheduled interval and that existing ingestion idempotency
handles any permitted retry or overlap.

The static Next.js application uses authenticated client requests to the Cloud Run API. The API verifies Firebase identity, verified email, and the current allowlist before returning published analytical data. The browser never accesses BigQuery or writes Firestore directly.

## Data Flow

### Cloud-only ingestion amendment

The approved [v1.1 cloud-only ingestion amendment](https://github.com/issacamara/tradvisor/issues/1#issuecomment-6110931290) supersedes future V1 requirements for a separate share-price revision store and point-in-time share-correction replay. Completed #14 and #42 remain historical delivery records; this amendment does not delete or reclassify their delivered work.

1. Existing ingestion functions retain incoming files and raw source evidence in GCS, then load company, share, dividend, financial, and rating data into the configured environment's Terraform-managed `stocks` dataset. Canonical `shares` observations are keyed by symbol and date; corrections may update that row while retaining the history needed for charts and indicator warm-up. V1 does not persist a separate share-price revision store or provide point-in-time replay of share corrections.
2. `shares-wf` starts the existing analytical Cloud Run Job after a shares import that wrote rows, and waits for it. It is import-driven, not a second fixed-time analytical schedule. A run without new files skips the job.
3. `shares` is the daily publication dependency. Changed `financials` rows are picked up by the next analytical run; they do not start one. `ratings` neither gates nor starts publication in V1 because the current analytical reader does not consume it. Adding ratings later requires an approved analytical-contract amendment.
4. There is no separate publication control plane. The job's own finite retries apply, and re-importing the same rows may publish a new revision of the same session.
5. The existing analytical job reads only the necessary partitioned BigQuery history, calculates indicators and Long-Term inputs, and writes an immutable publication batch.
6. The job validates the candidate batch and atomically updates `publication_state/current` only after all required serving documents are present.
7. Firestore serves compact, read-optimized publication documents. BigQuery remains the analytical source of truth and is never queried by an interactive request.
8. The API reads the active publication, returns typed availability states for missing or warming inputs, and exposes chart observations for the selected symbol.

## Components

| Component | Responsibility |
|---|---|
| Ingestion | Reuse the BRVM/RichBourse collection functions; retain incoming/raw source evidence in GCS plus source metadata, session date, and ingestion outcome. |
| BigQuery | Store canonical source tables, including dated `shares` rows keyed by symbol/date, and partitioned analytical inputs. |
| Analysis job | The single existing Cloud Run Job calculates EMA20/EMA50, RSI14, ATR14, traded-value liquidity, Swing entry state/strength, and Long-Term Growth research after an eligible input completion. |
| Firestore | Store immutable analytical batches and one active-publication pointer only. |
| Cloud Run API | Authenticate requests and expose read-only analytical resources. |
| Firebase Hosting | Deliver the static frontend. |
| Firebase Authentication | Authenticate users; the API additionally enforces verified-email and allowlist admission. |

## Analytical Rules

Swing uses EMA 20/50, Wilder RSI 14, Wilder ATR 14, and a 20-session traded-value liquidity window. A Buy requires an unrounded strength of at least 70, median traded value of at least 5,000,000 XOF, trading in at least 18 of the latest 20 exchange sessions, and all published structural guards. A result that cannot be established is explicitly `insufficient_data`; it is never inferred as Buy or Sell.

Long-Term V1 publishes Growth scores when required financial inputs are available. Dividend payments and conditional historical yield remain research facts; Dividend and Balanced composite scores are deferred. Every result identifies its batch, effective date, rule version, calculation status, and evidence references.

## Firestore Serving Model

| Document path | Responsibility |
|---|---|
| `analysis_batches/{batch_id}` | Batch manifest, source snapshot, rule version, session date, and publication timestamp. |
| `analysis_batches/{batch_id}/swing/{symbol}` | Swing entry state, strength, eligibility guards, and indicator evidence. |
| `analysis_batches/{batch_id}/long_term/{symbol}` | Growth score, advisory state, factor contributions, and evidence. |
| `analysis_batches/{batch_id}/charts/{symbol}` | Bounded dated close-price observations used by the frontend chart. |
| `publication_state/current` | Active complete batch identifier and publication metadata. |

These documents are rebuildable analytical serving copies. No user financial state is stored in Firestore.

## API Contract

The read-only API surface is:

| Endpoint | Purpose |
|---|---|
| `GET /v1/me` | Current admitted identity. |
| `GET /v1/swing/recommendations` | Published Swing screening results. |
| `GET /v1/long-term/rankings` | Published Long-Term Growth research. |
| `GET /v1/stocks/{symbol}` | Company and published analytical detail. |
| `GET /v1/stocks/{symbol}/chart` | Bounded close-price observations for a selected stock. |

Responses use the standard `data` and `meta` envelope and include explicit unavailable states. There are no mutation endpoints in V1.

## Deployment and Cost Controls

- Firebase Hosting serves the static frontend.
- Cloud Run API uses zero minimum instances and request-based billing.
- Heavy calculations run once per daily batch, preferably in BigQuery, not on interactive API requests.
- The existing analytical Cloud Run Job is the only recurring analytical compute. Each shares workflow execution starts at most one analytical execution.
- BigQuery source and analytical tables use partitioning and only select the necessary symbols, dates, and columns.
- Terraform declares development resources in `dev-tradvisor`; production remains isolated and read-only unless separately approved.
- Deploy through the repository GitHub Actions workflow after a committed, pushed change and passing CI.

## Security and Operations

- Firebase Authentication handles password, verification, and reset flows.
- The API fails closed if identity or allowlist admission cannot be verified.
- The frontend has no service-account credentials and no direct Firestore write capability.
- Published batches are immutable. A failed daily run leaves the most recent complete batch active and visible with its original date.
- A successful daily shares import must lead to an active publication based on that input; a failed refresh fails the workflow execution, which alerts only where monitoring is enabled. A failed or stale publication is surfaced as stale/unavailable, never hidden by an interactive BigQuery fallback.
- The shares workflow runs as the existing ingestion identity and starts the analytical job; it does not write Firestore.
- Logs contain operational metadata only and never carry user secrets or credentials.

## Publication-Orchestration Amendment

The owner approved completion-driven publication on 2026-10-18. On 2026-12-24
the owner chose to retire its separate control plane (service, queue, state
bucket and identity) because only the shares workflow used it. The shares
workflow now starts the analytical job itself.

This section describes target architecture and does not assert that it is
deployed. Deployment, schedule activation, development proof, and operational
changes remain separately approved delivery steps.

| Decision | Target architecture |
|---|---|
| Trigger | A shares import that wrote rows starts the analytical job from `shares-wf`; a fixed-time analytical schedule is not the normal path. |
| Dependencies | Shares are required for daily Swing/chart freshness. Changed financials appear after the next shares-driven run. Ratings are not a publication dependency. |
| Failure and retry | Import failure starts no job. Job failure preserves the active complete batch, uses the job's finite retry policy, and fails the workflow execution, which the workflow-failure alert covers where monitoring is enabled. The job does not start again until the next shares import that writes rows. |
| Freshness | No automated 15-minute latency alert remains. The UI must distinguish a chart-specific unavailable state from publication-wide unavailability. |
| Recovery | A manual job execution is recovery-only and requires separate owner approval. |

Schedule activation, Terraform apply, batch execution, and any paid query
remain separately approved operational actions.

## Retired V1 Surface

The former simulated-trading workflow, its API routes, frontend page, backend modules, Firestore documents, tests, and backlog artefacts are removed from V1. Future product work would require a new approved architecture and contract rather than reusing retired data or code.

## Approved Twelve-Factor Engineering Amendment

The owner approved R1–R7 on 2026-10-12, including complete DuckDB removal. The normative engineering detail, architecture impacts, requirement traceability, acceptance criteria, risks and sequencing are in [Gate 2 engineering amendment TF-1](../../docs/architecture/twelve-factor-amendment.md). It extends existing components without adding platform services or changing financial rules, API scope or V1 workflows.

| Decision | Approved target architecture |
|---|---|
| R1 — Dependencies | Lock complete Python dependency resolutions for backend and ingestion, retain npm locks, explicitly declare imported dependencies, and pin build/deployment tools and container digests. |
| R2 — Configuration | Share validated configuration contracts across API, jobs, ingestion and administration; require explicit environment and backing-service targets; provide secret-free `.env.example` documentation. Keep versioned financial rules distinct from deployment settings. |
| R3 — Backing services | Serve every interactive analytical read, including charts, only from the published Firestore batch; use typed unavailable states instead of BigQuery fallbacks. Terraform owns and protects all application/batch tables, including staging; retain retry identifiers and serialized writers without runtime table creation/replacement. |
| R4 — Build, release, run | Separate artifact build, release preparation and execution. Promote the verified backend image digest, bind artifacts/configuration/rules to a release manifest, and apply the exact approved saved Terraform plan. Build environment-specific static frontend artifacts from the same approved source and locks. |
| R5 — Processes | Remove DuckDB completely: dependencies, imports, local database configuration, persistence paths and DuckDB-specific tests. Use GCS/BigQuery/Firestore for durable state and disposable scratch only; credential-free tests use fixtures/test doubles. No replacement share-revision store or local-revision migration. |
| R6 — Logs | Extend `OperationalEvent` with consistent JSON stdout formatting across entry points, bounded sanitized attributes and safe failure handling; exclude raw provider payloads, credentials and user identifiers. Platform-managed retention remains 30 days. |
| R7 — Admin processes | Wrap existing admission, recovery and maintenance modules with thin commands using the approved backend image/configuration, explicit targets, operation-specific permissions, stable retry identifiers and conspicuous failures. Schema changes remain Terraform-owned. |

These are approved design requirements, not claims that the codebase is now compliant. Implementation must preserve existing resources and source evidence, pass focused checks and current-head review/CI, and obtain separate authorization for cloud plans/applies, migrations, paid queries, seeding, schedule activation or production changes.

Only the engineering amendment is synchronized with `../../docs/reference/tradvisor_architecture.md`. The pre-existing Swing guard/eligibility wording difference is preserved and requires separate owner reconciliation before any financial-rule change; TF-1 does not choose between those formulations.
