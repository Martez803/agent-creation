# Agent Creation

Building AI agents for enterprise workflows — prompts, evals, and decision intelligence.

By Martez Lee. Built in public, ~3 hours a week.

## How this repo works

- `prompts/` — versioned prompts; every change has a reason and a score
- `evals/` — synthetic test cases and scoring; evals before demos
- `src/` — agent code
- `docs/` — design notes and build log

## Guardrails

- Synthetic data only — no employer data, code, or IP
- No secrets in the repo; copy `.env.example` to `.env` locally
- If it isn't measured, it isn't shipped

## Status

**Build #1: Workflow Triage Agent** — routes synthetic enterprise requests
(IT / HR / Finance / Ops) to a category, priority, owning queue, next action,
and escalation decision, scored against a 20-case eval set.

### Prompt v1 → v2 on gemini-3.5-flash-lite (2026-12-29)

Same 20 cases, same model, both runs 20/20 completed with 0 errors.
Results: `evals/results/triage-v1-20261229T211556Z.json` and
`evals/results/triage-v2-20261229T212013Z.json`.

| Metric | v1 | v2 |
| --- | --- | --- |
| Schema valid | 100% | 100% |
| Category accuracy | 100% | 100% |
| Queue accuracy | 95% | **100%** |
| Priority accuracy | 75% | **95%** |
| Escalation precision / recall | 88.9% / 100% | **100% / 100%** |
| Ambiguous abstention | 3/3 | 3/3 |
| Exact-match cases | 14/20 | **19/20** |

What changed: v1's failures were priority inflation (all 5 priority misses
one level too urgent), one single-user P1 wrongly escalated as a major
outage, and one Ops queue mix-up (room booking → Facilities instead of
Workplace). Prompt v2 (`prompts/triage-v2.md`) added a calibrated priority
rubric, decided escalation separately from priority, and defined every
queue. It fixed all 6 v1 failures; its one new miss is a VPN password reset
rated P4 instead of P3 — the calibration overshot slightly on routine
access requests. That tradeoff is the next prompt iteration, ideally
checked against a larger held-out case set rather than these same 20 cases.
