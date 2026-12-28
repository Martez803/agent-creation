# Workflow Triage Agent — concept lock

Locked: 2026-12-28. First product build for Martez's enterprise workflow agents + evals pivot.
AgentEval is the evaluation layer inside this product, not a separate build.

## What it does

Takes a synthetic enterprise request (IT / HR / Finance / Ops) and returns a structured routing decision:

```json
{
  "category": "IT | HR | Finance | Ops",
  "priority": "P1 | P2 | P3 | P4",
  "queue": "string",
  "next_action": "string",
  "confidence": 0.0,
  "escalate": false,
  "reason": "one line"
}
```

## V1 scope (deliberately small)

- 20 synthetic cases in `evals/cases.json`, including 3 deliberately ambiguous and several that must escalate (safety, legal, large money movement)
- One versioned prompt: `prompts/triage-v1.md`
- Eval scoring per field: routing accuracy, priority accuracy, escalation precision, abstention on ambiguous cases
- Baseline run recorded before any prompt tweaking; README shows baseline vs improved

## Out of scope for v1

- Real integrations, real data, auth, UI polish
- Multi-agent orchestration

## First 3-hour session

1. 0:00–0:30 — review schema, adjust queues/priorities to taste
2. 0:30–1:30 — review/extend the 20 eval cases; expected answers are the product spec
3. 1:30–2:30 — run prompt v1 against all 20, record baseline scores
4. 2:30–3:00 — log top 3 failure patterns as prompt v2 agenda; commit
