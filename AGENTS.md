# Agent rules for this repo

You are helping Martez Lee build AI agents for enterprise workflows.
Specialty: enterprise workflow agents + evals. Not deep CRM specialization.

## Non-negotiables

- Synthetic data only. Never use or invent employer data, customer data, or real personal data.
- Never commit secrets or API keys. Keys live in `.env` (gitignored); document names in `.env.example`.
- Evals before demos: every prompt change gets scored against `evals/` before it is called done.
- Prompts are versioned in `prompts/` — new version, new file or clear changelog entry.
- Structured outputs over free text where a downstream system consumes the result.
- Plan before editing: propose the change, then implement.
- Small, meaningful commits with messages that say why.

## Working style

- Martez builds ~3 hours/week. Scope tasks to fit one session.
- Explain tradeoffs briefly; recommend one path.
- Prefer Python, simple dependencies, readable code.
