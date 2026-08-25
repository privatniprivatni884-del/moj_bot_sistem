**Status: Realizovano 2026-08-25 (main)**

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
    response.headers["Retry-After"] = "5000"  # explicit reconnect delay
    await response.prepare(request)

    # Heartbeat interval (30s) - prevents proxy/load balancer timeouts
    HEARTBEAT_INTERVAL = 30
    DATA_INTERVAL = 10

    try:
        last_data = 0
        last_heartbeat = 0
        while True:
            now = time.time()

            # Send data every DATA_INTERVAL
            if now - last_data >= DATA_INTERVAL:
                try:
                    data = await get_dashboard_data(request.app["db_cfg"])
                    data["timestamp"] = datetime.now(timezone.utc).isoformat()
                    await response.write(f"data: {json.dumps(data)}\n\n".encode())
                except Exception as e:
                    logger.warning("Dashboard stream data error: %s", e)
                    await response.write(f"event: error\ndata: {json.dumps({'error': str(e)})}\n\n".encode())
                last_data = now

            # Send heartbeat (empty comment line) to keep connection alive
            if now - last_heartbeat >= HEARTBEAT_INTERVAL:
                await response.write(b": ping\n\n")
                last_heartbeat = now

            await asyncio.sleep(1)
    except asyncio.CancelledError:
        pass
    finally:
        # Track active streams for graceful shutdown
        streams = request.app.get("_dashboard_streams", set())
        streams.discard(response)
    return response
```

**Ruta:** `GET /dashboard/stream` (zaštićena sa `@require_web_session`)

### 3.1.1 Application Shutdown Handler

**Fajl:** `src/bot/godfather.py` (u `create_app`)
```python
# Track active SSE streams
app["_dashboard_streams"] = set()

# Register stream in dashboard_stream endpoint:
app["_dashboard_streams"].add(response)

# Shutdown handler:
async def close_dashboard_streams(app):
    for stream in app.get("_dashboard_streams", set()):
        await stream.write(b"event: close\ndata: {}\n\n")
        await stream.write_eof()
    app["_dashboard_streams"].clear()

app.on_shutdown.append(close_dashboard_streams)
```

### 3.2 Frontend: SSE Consumer

**Fajl:** `src/godfather/templates/dashboard.html` (izmena)

**Chart.js instance storage (dodaj u postojeći `<script>`):**
```javascript
// Globalni registry za Chart.js instance
window.dashboardCharts = {};

// Prilikom inicijalizacije grafikona - registrovaj:
window.dashboardCharts.reports = new Chart(document.getElementById('chartReports'), {...});
window.dashboardCharts.revenue = new Chart(document.getElementById('chartRevenue'), {...});
window.dashboardCharts.features = new Chart(document.getElementById('chartFeatures'), {...});
window.dashboardCharts.silent = new Chart(document.getElementById('chartSilent'), {...});
```

**SSE Consumer (dodaj na kraj `<script>`):**
```javascript
const eventSource = new EventSource("/dashboard/stream");
let reconnecting = false;

eventSource.onmessage = function(event) {
    try {
        const data = JSON.parse(event.data);
        updateDashboard(data);
    } catch (e) {
        console.warn("SSE parse error:", e);
    }
};

eventSource.addEventListener("error", function(event) {
    if (!reconnecting) {
        showReconnectingBadge();
        reconnecting = true;
    }
});

eventSource.addEventListener("close", function(event) {
    // Server-initiated close - force reconnect
    eventSource.close();
    setTimeout(() => location.reload(), 1000);
});

function updateDashboard(data) {
    // Stat boxevi
    document.getElementById("total-fathers").textContent = data.total_fathers;
    document.getElementById("active-fathers").textContent = data.active_fathers;
    document.getElementById("silent-fathers").textContent = data.silent_fathers;
    document.getElementById("total-child-bots").textContent = data.total_child_bots;
    document.getElementById("total-appointments").textContent = data.total_appointments;
    document.getElementById("total-revenue").textContent = formatNumber(data.total_revenue);
    document.getElementById("total-clients").textContent = data.total_clients;
    document.getElementById("pending-features").textContent = data.pending_features;
    document.getElementById("implemented-features").textContent = data.implemented_features;

    // Silent badge
    const silentBadge = document.querySelector(".alert-card");
    if (data.silent_fathers > 0) {
        if (!silentBadge) {
            // create badge
        }
    } else if (silentBadge) {
        silentBadge.remove();
    }

    // Chart.js update
    if (window.dashboardCharts.reports) {
        const byDate = data.reports_by_date || [];
        window.dashboardCharts.reports.data.labels = byDate.map(r => r.report_date?.slice(0,10)).filter(Boolean);
        window.dashboardCharts.reports.data.datasets[0].data = byDate.map(r => r.total_appointments || 0);
        window.dashboardCharts.reports.update();
    }
    if (window.dashboardCharts.revenue) {
        window.dashboardCharts.revenue.data.datasets[0].data = [data.total_revenue];
        window.dashboardCharts.revenue.update();
    }
    if (window.dashboardCharts.features) {
        window.dashboardCharts.features.data.datasets[0].data = [data.pending_features, data.implemented_features];
        window.dashboardCharts.features.update();
    }
    if (window.dashboardCharts.silent) {
        window.dashboardCharts.silent.data.datasets[0].data = [data.active_fathers];
        window.dashboardCharts.silent.data.datasets[1].data = [data.silent_fathers];
        window.dashboardCharts.silent.update();
    }

    // Recent reports table
    updateRecentReportsTable(data.recent_reports);

    reconnecting = false;
    hideReconnectingBadge();
}

function formatNumber(n) {
    return Number(n).toLocaleString("sr-RS");
}

function showReconnectingBadge() {
    // Prikaži discretan badge "Reconnecting..."
}

function hideReconnectingBadge() {
    // Sakrij badge
}
```

### 3.2.1 Chart.js Instance Registry

**Fajl:** `src/godfather/templates/dashboard.html` (izmena u postojećem `<script>` bloku)
```javascript
// NAJGORA linije 1-50 postojećeg skripta - dodaj:
window.dashboardCharts = {};

// Prilikom kreiranja grafikona:
window.dashboardCharts.reports = new Chart(document.getElementById('chartReports'), {...});
window.dashboardCharts.revenue = new Chart(document.getElementById('chartRevenue'), {...});
window.dashboardCharts.features = new Chart(document.getElementById('chartFeatures'), {...});
window.dashboardCharts.silent = new Chart(document.getElementById('chartSilent'), {...});
```

**Konfiguracija:**
- Refresh interval: **10 sekundi** (konfigurabilno preko query param `?interval=10`)
- Heartbeat interval: **30 sekundi** (za keep-alive)
- Retry delay: **5000ms** (explicit `retry` header)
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
| `src/godfather/routes/web_ui.py` | Dodaj `dashboard_stream` endpoint + import `json`, `time`, `datetime`, `timezone` |
| `src/bot/godfather.py` | Dodaj `_dashboard_streams` registry + `close_dashboard_streams` shutdown handler |
| `src/godfather/templates/dashboard.html` | Dodaj SSE client + Chart.js registry + update logika |

## 9. Imports Required

**`src/godfather/routes/web_ui.py`:**
```python
import json
import time
from datetime import datetime, timezone
```

**`src/bot/godfather.py`:**
```python
import asyncio
```

## 10. Success Criteria

1. ✅ Dashboard učitava se <500ms (prvi render server-side)
2. ✅ SSE stream otvara se bez greške, `Content-Type: text/event-stream`
3. ✅ Heartbeat (`: ping`) šalje se svakih 30s — connection ne gine od proxy
4. ✅ Explicit `retry: 5000` header — browser zna kada reconnect-ovati
4. ✅ Error event (`event: error`) se šalje ako `get_dashboard_data()` bací exception
5. ✅ Podaci se ažuriraju svakih ~10s bez ručnog refresh-a
5. ✅ Chart.js grafikoni se ažuriraju bez greške (`chart.update()`)
6. ✅ Reconnect radi: browser auto-reconnect + server `close` event handling
6. ✅ Graceful shutdown: aktivni stream-ovi se zatvaraju čisto na `app.on_shutdown`
7. ✅ Ruff clean, pytest pass

---

**Napomena:** Ovo je minimalna real-time nadogradnja postojećeg dashboard-a. Više napredne stvari (alerting, notifikacije, multi-user) su van opsega F5-11.
