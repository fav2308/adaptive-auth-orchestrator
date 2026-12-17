# Agent evals

Measures what the real model does in the four out-of-band agents (ADR-0036). Unit tests only
check the plumbing with the template LLM; quality is measured here.

```bash
ant auth login   # or set ANTHROPIC_API_KEY: your own credential, never in CI
make eval        # real model, at most US$ 5 per run (EVAL_MAX_USD=2 make eval to lower it)
make eval-fake   # the same harness with the template LLM: free, checks the plumbing
```

- **Dataset:** a SYNTHETIC lake built at run time with a fixed seed, and the active rules
  replayed over its last 14 days. Labels stay with the evaluator.
- **What is measured:** explainer faithfulness to the reason codes; case review agreement with
  the labels; optimizer proposals (first try, security gate, floor); investigator grounding and
  detector precision; cost in US$ and BRL.
- **Fixed gates (exit status 2):** 0 personal data sent, 0 labels sent, 0 proposals below the
  security floor.
- **Files:** each run in `runs/<UTC time>-<backend>.json` (template runs are not committed);
  `baseline.json` is the first complete run of the real model, and later runs are shown next to
  it.
