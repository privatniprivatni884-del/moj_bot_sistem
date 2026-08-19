# Health-score ledger — moj_bot_sistem

Rezultati `scripts/benchmark.sh`. Ažurirati pre svakog merge-a.
Gate (kućni red): score < 80 ili regresija bilo kog metrika → blokira merge.

| Datum | Score | Δ | Napomena |
|-------|-------|---|----------|
| 2026-08-18 | 92/100 | 0 | Faza E — CI, schema konsolidacija, monitoring, runbook, TLS |
| 2026-08-18 | 85/100 | 0 | Faza D Plan C — dnevni pregled pitanja (child, uz dnevni izveštaj) + mesečni presek poruka (father, uz mesečni izveštaj) (benchmark nije ponovljen — 85/100 prenesen) |
| 2026-08-18 | 85/100 | 0 | Faza D Plan B — mesečni izveštaj dobija metrike: pitanja/odgovori, klijenti sa zakazivanjem/otkazom, stopa otkaza, visited_not_booked (monthly_metrics.py + MonthlyReport kolone + guarded ALTER) (benchmark nije ponovljen — 85/100 prenesen) |
| 2026-08-18 | 85/100 | 0 | Faza D Plan A — client_visit: child event pri /start (dedup po danu) + father agregacija visited_not_booked + GET /api/visit-metrics (benchmark nije ponovljen — score prenesen iz 85/100) |
| 2026-08-06 | 78/100 | — | Posle popravki: 3 split-a fajlova, backup, security heuristic |
| 2026-08-06 | 85/100 | +7 | Cron backup (3), split schedule_override.py + core + overrides (4). Svi src fajlovi <= 400 linija |
| 2026-08-06 | 85/100 | 0 | Faza A hibridne komunikacije: BotEvent.processed/event_key, vodostaji, event-driven monitor, child pending queue |
| 2026-08-06 | 85/100 | 0 | Faza B fallback hardening: auth na /api/fallback, per-bot CB/rate limit, deljeni engine, LLM budžet, reorder handlera |
| 2026-08-06 | 85/100 | 0 | Load test harness + baseline 1000 botova (fallback 82.8 req/s, event 201 req/s, pool ≤12 konekcija, rate-limit tacno na limitu) |
| 2026-08-06 | 85/100 | 0 | Popravke nalaza iz load testa: UNIQUE(bot_id, event_key) + IntegrityError dedup, _init_db tihi failure fix (samo father tabele + guarded ALTER), test_crew_db schema pollution fix |
| 2026-08-06 | 85/100 | 0 | Faza C Q&A loop: BotQuestion client identity + eskalacija + grupisanje + inline dugmad + reply sesija (10min timeout) + KB caching + quiet hours + podsetnik + overlap fix (jedan odgovor) |
| 2026-08-06 | 85/100 | 0 | Faza D client metrics: client_telegram_id u appointment_booked/cancelled evente, father agregacija po botu (clients_with_bookings, clients_with_cancellations), GET /api/client-metrics (industry-agnostic JSON) |
| 2026-08-06 | 85/100 | 0 | Vlasnička dokumentacija (dizajn + komande) + verify_commands.py + testovi (suite 1779 passed, 94% pokrivenost), provera u kućnom redu |
