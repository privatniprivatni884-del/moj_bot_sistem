# Health-score ledger — moj_bot_sistem

Rezultati `scripts/benchmark.sh`. Ažurirati pre svakog merge-a.
Gate (kućni red): score < 80 ili regresija bilo kog metrika → blokira merge.

| Datum | Score | Δ | Napomena |
|-------|-------|---|----------|
| 2026-08-06 | 78/100 | — | Posle popravki: 3 split-a fajlova, backup, security heuristic |
| 2026-08-06 | 85/100 | +7 | Cron backup (3), split schedule_override.py + core + overrides (4). Svi src fajlovi <= 400 linija |
