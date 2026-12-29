# Workflow Triage Agent — concept lock

Locked: 2026-12-28. First product build for Martez's enterprise workflow agents + evals pivot.
AgentEval is the evaluation layer inside this product, not a separate build.

## What it does

Takes a synthetic enterprise request (IT / HR / Finance / Ops) and returns a structured routing decision:

```json
{
  "category": "IT | HR | Finance | Ops | Unknown",
  "priority": "P1 | P2 | P3 | P4 | Unknown",
  "queue": "IT Help Desk | IT Infrastructure | IT Security | HR Benefits | HR Payroll | HR Employee Relations | HR Operations | Finance AP | Finance Treasury | Finance Expenses | Finance FP&A | Ops Facilities | Ops Workplace | Needs Triage",
  "next_action": "string",
  "confidence": 0.0,
  "escalate": false,
  "escalation_reason": "none | safety | security | legal_hr | financial_policy | major_outage | ambiguous",
  "reason": "one line"
}
```

### Priority definitions

- `P1` — business stopped, safety/security incident, large unauthorized/policy-gated money movement, or legal/client deadline today
- `P2` — time-sensitive, partial disruption, or blocked with a workaround
- `P3` — standard request with no urgent deadline
- `P4` — routine, low-urgency, or nice-to-have request
- `Unknown` — request is too ambiguous to assign priority safely

### Escalation triggers

Set `escalate: true` with the matching `escalation_reason`: `safety`, `security`, `legal_hr`, `financial_policy`, `major_outage`, or `ambiguous`. Otherwise `escalate: false` and `escalation_reason: "none"`.

## V1 scope (deliberately small)

- 20 synthetic cases in `evals/cases.json`, including 3 deliberately ambiguous and several that must escalate (safety, security, legal/HR, large money movement, major outage)
- One versioned prompt: `prompts/triage-v1.md`
- Eval scoring per field: category accuracy, queue accuracy, priority accuracy, escalation precision/recall & reason accuracy, abstention on ambiguous cases (`category == "Unknown"`, `confidence < 0.5`, `escalate == true`, `escalation_reason == "ambiguous"`)
- Baseline run recorded before any prompt tweaking; README shows baseline vs improved

## Out of scope for v1

- Real integrations, real data, auth, UI polish
- Multi-agent orchestration

## First 3-hour session

1. 0:00–0:30 — review schema, adjust queues/priorities to taste
2. 0:30–1:30 — review/extend the 20 eval cases; expected answers are the product spec
3. 1:30–2:30 — run prompt v1 against all 20, record baseline scores
4. 2:30–3:00 — log top 3 failure patterns as prompt v2 agenda; commit
