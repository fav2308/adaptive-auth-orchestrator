# Metrics

**North Star:** secured authentications per BRL spent, at constant fraud loss.

| Metric | Definition | Cut by |
|---|---|---|
| Frictionless rate | % of events allowed without challenge | consumer, use_case |
| Avg cost per auth (BRL) | Σ cost_event / authentications | consumer, cost_center, factor |
| Cost per completed transaction | cost / approved transactions | consumer |
| Cost by category | factor vs. enrichment (device, bureau) | cost_center |
| Savings vs. static policy | cost of "always strongest factor" at same volume − real cost | consumer |
| Fraud loss (bps) / false positive rate | fraud value ÷ approved value; legit users challenged/denied | use_case |
| Challenge success / abandonment | passed vs. abandoned challenges | factor |
| Decision latency p50/p95/p99 | end-to-end decision time | use_case |
| Provider timeout rate | enrichment calls timing out | provider |
| Budget consumption | spend ÷ monthly budget | cost_center |
| Reconciliation gap | Σ attributed cost − orchestrator total (and vs. invoice) | month |

## Example showback view (target)
| Cost center | Use case | Factor | Attempts | Cost (BRL) |
|---|---|---|---|---|
| CC-4120 cards | credit_request | face_biometrics | 12,400 | R$ X |
| CC-2210 registry | profile_change | otp_whatsapp | 8,900 | R$ X |
| CC-2210 registry | profile_change | face_biometrics | 1,300 | R$ X |
