# Mimir roadmap and handoff

Last updated: 2026-12-19

This document records what has already landed, what was validated in the live
deployment, and the recommended next phase. It is a handoff for the next agent
or maintainer; it does not authorize a merge, deployment, paid service, new
credential, or change to alert thresholds. Those decisions remain with the
repository owner.

Coordination issue: https://github.com/Trillius-ai/agent-bridge/issues/5

## Current state

- `main` after the Eurostat fix: `30d7173d49f4765ee8ce885c2467e3a1e9239a8b`.
- Phases 2, 3 and 4 are merged.
- The live deployment was updated through the existing CD path and reported
  healthy after the Phase 4 and Eurostat deployments.
- No Phase 5 was formally defined before this handoff. The recommendation
  below names archive search as Phase 5, and the owner approved implementing
  it after this plan was recorded.

## Landed work

### Phase 2 — traceable headline evidence and local analysis

Merged in PR #2 at `30292ed35db41a743f8bcebc3b4fa23ee9d3b21f`.

- Conservative grouping of similar headlines.
- Traceable evidence for headline claims.
- Distinction between editorial sources and republications; independence is
  not presumed.
- Individual RSS caching.
- Optional Ollama synthesis with validated references.
- Deterministic fallback when Ollama is unavailable or returns an invalid
  response.
- Claims are not classified as established facts merely because they appear
  in headlines.

### Phase 3 — public humanitarian context and seismic comparison

Merged in PR #3 at `8f90d8923eddfcd2126403e9c8459e8972905a98`.

- Public humanitarian context from Eurostat asylum data for Portugal and
  EU27.
- World Bank refugee indicators.
- USGS/EMSC seismic catalogue comparison with unique matched pairs.
- The tension-index formula was not changed by this phase.

### Phase 4 — forecast evaluation and analytical notices

Merged in PR #4 at `febc7e3120d2bac1cce40563b6cb5860e21cd373`.

- Versioned forecast evaluation.
- Durable SQLite forecast archive/history.
- `GET /api/forecasts` endpoint.
- Brier score and calibration by question.
- Local analytical notices.
- The tension-index formula was not changed by this phase.

### Eurostat correction

Merged in PR #5 at `30d7173d49f4765ee8ce885c2467e3a1e9239a8b`
(fix commit `f8753d40bc54993cf94bd78d872ec6ba60a98282`).

- In `osint_mundo/humanitarian.py`, replaced the non-existent
  `asyl_app=FST_APP` filter with `applicant=FRST` in both the filter set and
  API URL.
- Added a regression test in `tests/test_phase3.py`.
- The corrected live query returned HTTP 200 and a valid data cube.

## Live validation recorded on 2026-12-19

- Phase 4 deployment completed healthily at 17:56 WET.
- `/api/forecasts` returned HTTP 200 with 26 forecasts, Brier score 0.3969,
  calibration data and analytical notices.
- `/health` was `ok`, with zero source errors. The known stale-data warnings
  for `news_conflict_30d` and `ship_tracks` remained.
- EMSC was live: USGS 18 events versus EMSC 20 events, with matched pairs.
- Ollama was not installed in the live environment, so synthesis correctly
  used the deterministic fallback.
- Eurostat was initially broken by the wrong dimension described above.
- After PR #5 merged, CD waited for green CI and completed a healthy deploy
  at 18:06:52 WET.
- Eurostat was then live in `/api` with status `ok`:
  - Portugal, 2025: 1,755 first-time asylum applicants.
  - EU27, 2025: 672,350 first-time asylum applicants.
- World Bank remained unavailable in that validation and needs revalidation;
  the failure appeared external or transient.

## Phase 5 — archive search with SQLite FTS5

Implement full-text search over data Mimir already stores, before adding new
external sources. This is local, has no new service cost, and needs no new API
key.

Scope:

1. Inventory the durable SQLite/archive tables and decide which public-source
   records are searchable. Start with headlines/evidence and forecast
   questions/outcomes if their schemas are stable.
2. Add an FTS5 virtual table and a deterministic rebuild/backfill path.
   Rebuilding the index must not mutate or delete the source archive.
3. Keep indexing incremental for new records and make duplicate ingestion
   idempotent.
4. Expose a bounded search API, for example `GET /api/search?q=...`, with:
   - input length and result-count limits;
   - deterministic ordering and pagination;
   - source, timestamp and evidence/reference fields in each result;
   - no raw SQL or FTS syntax passed through unsanitised.
5. Add a small UI entry point only after the API contract is tested. Preserve
   the existing interface and English/Portuguese UI behaviour; headlines stay
   in their original language unless the existing translator path is used.
6. Add offline tests for indexing, rebuild, duplicate records, empty query,
   malformed FTS syntax, pagination, Unicode/Portuguese text, and records
   without optional fields.
7. Validate against a copy or fixture of the archive, then in the live
   deployment after an owner-approved merge and normal CD.

Acceptance criteria:

- Search returns traceable records with source and timestamp.
- Rebuild is repeatable and does not lose archive data.
- Duplicate ingestion does not duplicate search results.
- Query failures degrade to an empty/error response without breaking `/api`
  or `/health`.
- No new paid service, credential, personal-data collection or individual
  tracking is introduced.
- Existing tests and CI pass.

## Other pending work

### Revalidate World Bank

Retry the World Bank indicators and record the HTTP status, endpoint behaviour
and whether the failure is transient. If the upstream contract changed, make
the smallest fix in a branch and PR with an offline regression test. Do not
silently replace the source or invent values.

### Longitudinal forecast calibration

Phase 4 created the archive and scoring base. Meaningful calibration now
depends on accumulating weeks of resolved forecasts. Future work should
report sample size alongside Brier/calibration and avoid drawing conclusions
from small samples.

### New sources

Evaluate each source separately before implementation: public access, terms,
rate limits, credential requirements, cost, data quality, failure behaviour
and whether it changes the tension index. NASA FIRMS was previously recorded
as having an invalid key; do not register or replace credentials without the
owner's explicit decision.

### Alerts

Analytical notices are local. Any new external alert must preserve the
owner's existing high thresholds and deduplication rules so the system does
not return to noisy notifications. Composite anomaly alone must not generate
a chat/push alert.

### Optional Ollama

Ollama is optional and currently absent from the live environment. Installing
it would consume RAM, disk and electricity. Only evaluate it with measured
resource cost and keep the deterministic fallback and validated-reference
requirements.

## Working rules for the next agent

- Work in a branch and open a PR; do not merge without the owner's decision.
- Do not deploy manually outside the established CD path unless the owner
  explicitly asks for a forced CD cycle.
- Preserve local deployment configuration and archive/history data.
- Prefer public sources and measured data; do not guess impact or classify
  unverified claims as facts.
- Keep secrets and personal data out of the repository and issues.
- Record validation results, risks and rollback notes in the coordination
  issue and PR.
