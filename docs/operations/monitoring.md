# V1 Monitoring Contract

The application emits bounded operational events for ingestion, publication, API and worker outcomes. Events contain workflow names, result classes, durations, bounded counts and sanitized error codes only. Credentials, tokens, user identifiers, email addresses, request bodies and provider response payloads are excluded.

## Signals

| Signal | Stale/failed condition | Operator action |
| --- | --- | --- |
| Scheduler delivery | Scheduler cannot create an execution for `shares`, `dividends`, or `ratings`, or cannot invoke the FI-1 financial job | Inspect the sanitized Scheduler identity and HTTP status; a 2xx response means execution accepted, not completed |
| Workflow execution | A named `shares-wf`, `dividends-wf`, or `ratings-wf` execution reaches terminal `FAILED` | Inspect the sanitized Workflow identity and terminal outcome; this is independent of Scheduler delivery acceptance |
| FI-1 job | A financial (`financials`) job execution fails or exceeds its 60-minute bound | Inspect the short terminal symbol outcomes, post-commit insert/update counts, and brief failure stage/error-class messages; source documents, prompts, responses and credentials are not retained |
| Analytical refresh | The analytical job fails after its bounded retries, so `shares-wf` reaches terminal `FAILED` | Inspect the job's sanitized failure event and preserve the last complete batch; do not manually run the job without separate owner approval |
| Worker | A worker failure or retry budget exhaustion is recorded | Inspect bounded retry and recovery state; keep pending mutations fenced |
| Backup | Backup age exceeds the configured operational threshold or a health check fails | Use the isolated restore runbook; do not restore into the active target |
| Cost driver | Bounded query, extraction, retry or transfer counters exceed their declared budget | Pause the relevant development schedule and obtain owner approval before increasing limits |

Application logs are retained for thirty days. Alert evaluation is finite and scheduled; this contract does not keep a service warm, activate schedules, or promise a fixed monthly bill.

FI-1 prints one short terminal outcome per processed symbol, insert/update counts only after a validated managed-write receipt, and brief messages for fatal state, selector, lease, writer, completion, configuration, or deadline failures. It does not print candidate selection/skip/PDF/text/provider/phase details; source documents, titles, links, prompts, responses, credentials, and exception bodies are never logged. The generic event formatter remains available to other entrypoints.
