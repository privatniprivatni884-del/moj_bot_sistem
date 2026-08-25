# F5-11: Live Dashboard — Real-time Monitoring

## 1. Cilj

Proširiti postojeći dashboard (`/dashboard` u godfather web UI) sa **real-time ažuriranjima** bez ručnog refresh-a. Koristi **Server-Sent Events (SSE)** za jednostavnost i kompatibilnost sa postojećim aiohttp + Jinja2 stackom.

## 2. Arhitektura

```
┌─────────────────┐     SSE      ┌──────────────────┐
│  Browser        │ ──────────►  │  Godfather aiohttp│
│  dashboard.html │  (stream)    │  /dashboard/stream│
└─────────────────┘              └──────────────────┘
                                     │
                                     ▼
                          ┌──────────────────────┐
                          │  get_dashboard_data() │
                          │  (svakih N sekundi)   │
                          └──────────────────────┘
```

**Zašto SSE a ne WebSocket?**
- Jedniji za implementaciju (jednosmerni stream server→client)
- Automatski reconnect u browseru
- Radi preko standardnog HTTP/1.1 (proxy-friendly)
- Dovoljan za dashboard (server → client, ne obrnuto)

## 3. Komponente

### 3.1 Backend: SSE Endpoint

**Fajl:** `src/godfather/routes/web_ui.py` (novi endpoint)
```python
@require_web_session
async def dashboard_stream(request: web.Request) -> web.StreamResponse:
    """SSE stream za real-time dashboard podatke."""
    response = web.StreamResponse()
    response.headers["Content-Type"] = "text/event-stream"
    response.headers["Cache-Control"] = "no-cache"
    response.headers["Connection"] = "keep-alive"
    await response.prepare(request)

    try:
        while True:
            data = await get_dashboard_data(request.app["db_cfg"])
            # Formatiraj kao SSE: "data: <JSON>\n\n"
            await response.write(f"data: {json.dumps(data)}\n\n".encode())
            await asyncio.sleep(10)  # refresh interval
    except asyncio.CancelledError:
        pass
    return response
```

**Ruta:** `GET /dashboard/stream` (zaštićena sa `@require_web_session`)

### 3.2 Frontend: SSE Consumer

**Fajl:** `src/godfather/templates/dashboard.html` (izmena)
- Dodaj `<script>` koji otvara `EventSource("/dashboard/stream")`
- Pri `message` event-u: parsiraj JSON, ažuriraj DOM (stat boxevi, tabele, Chart.js instance)
- Chart.js: `chart.data.datasets[0].data = newData; chart.update()`

### 3.3 Konfiguracija

- Refresh interval: **10 sekundi** (konfigurabilno preko query param `?interval=10`)
- Timeout za SSE: 30s bez poruke → browser automatski reconnect

## 4. Podaci za Real-time Ažuriranje

Sadržaj SSE payload-a (isti kao `get_dashboard_data` + timestamp):
```json
{
  "total_fathers": 5,
  "active_fathers": 4,
  "silent_fathers": 1,
  "total_child_bots": 12,
  "total_appointments": 150,
  "total_revenue": 125000,
  "total_clients": 45,
  "pending_features": 3,
  "implemented_features": 12,
  "recent_reports": [...],
  "reports_by_date": [...],
  "timestamp": "2026-08-25T14:30:00Z"
}
```

## 5. UI Ponašanje

- **Prvo učitavanje**: Jinja2 template renderuje početne podatke (brz "first paint")
- **SSE konekcija**: otvara se odmah posle load, preuzima nadmetanje
- **Reconnect**: browser radi automatski; server šalje `retry: 5000` header
- **Greske**: ako SSE padne, UI prikaže discretan "reconnecting..." badge, nastavlja sa postojećim podacima

## 6. Testiranje

- **Unit**: test SSE endpoint vraća `text/event-stream`, valid JSON payload
- **Integration**: otvori SSE stream, proveri da `data:` poruke stižu svakih ~10s
- **UI**: Chart.js `update()` poziva se bez greške

## 7. Fajlovi za Izmenu

| Fajl | Promena |
|------|---------|
| `src/godfather/routes/web_ui.py` | Dodaj `dashboard_stream` endpoint |
| `src/godfather/templates/dashboard.html` | Dodaj SSE client + Chart.js update logika |
| `src/godfather/routes/__init__.py` | (nema promene, routes su u web_ui.py) |

## 8. Success Criteria

1. ✅ Dashboard učitava se <500ms (prvi render server-side)
2. ✅ SSE stream otvara se bez greške, `Content-Type: text/event-stream`
3. ✅ Podaci se ažuriraju svakih ~10s bez ručnog refresh-a
4. ✅ Chart.js grafikoni se ažuriraju bez greške (`chart.update()`)
5. ✅ Reconnect radi ako se stream prekine
5. ✅ Ruff clean, pytest pass

---

**Napomena:** Ovo je minimalna real-time nadogradnja postojećeg dashboard-a. Više napredne stvari (alerting, notifikacije, multi-user) su van opsega F5-11.
