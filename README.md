# Resource Exchange

**Resource Exchange** is a single-page live matching-engine lab. It replays a
timestamped order workbook against a price-time priority exchange and streams
the book, trades, heap internals, and process telemetry to the browser in real
time.

The project is deliberately small: Django + Channels + vanilla JavaScript, no
Node build step, no Redis, and no Celery. It is a data-structures demonstration
first and a production exchange second.

---

## What it does

1. You drop an `.xlsx` workbook into the browser. SheetJS parses it locally and
   the orders are staged in a **min-heap keyed by timestamp**.
2. A simulation clock plays those orders through `/ws/exchange/` at
   0.5x, 1x, 4x, or 20x. You can pause, step one order, or reset and replay.
3. The server matches each order against a per-resource order book:
   - buy side is a max-heap (`heapq` with negated prices),
   - sell side is a min-heap,
   - equal prices use timestamp, then arrival sequence (price-time priority),
   - partial fills are supported and the remainder rests on the book.
4. Every order, fill, trade, and run is written to MySQL (or SQLite if you
   prefer). The dashboard gets a snapshot of the book plus engine metrics with
   every acknowledgement.
5. A separate WebSocket telemetry loop streams process memory, CPU, heap
   operations, match latency, trade throughput, and book sizes.
6. The UI renders a live ladder, an optional binary **heap-tree view**, a trade
   tape, and memory/throughput charts. Bid and ask levels animate as they fill.

---

## Architecture

```
 Excel workbook
      │  SheetJS (browser)
      ▼
 staging min-heap (timestamp)
      │  simulation clock: play / pause / step / speed / reset
      ▼
 WebSocket /ws/exchange/  ───────────►  Channels consumer
                                            │ database_sync_to_async
                                            ▼
                                   ExchangeService
                                    ├─ per-resource OrderBook
                                    │   ├─ buy max-heap
                                    │   └─ sell min-heap
                                    ├─ MatchStats + Metrics
                                    └─ Run / Order / Trade rows
                                            │
          ack {order, fills, book, heap, metrics}
          telemetry {RSS, Py heap, CPU, ops, ...}
                                            ▼
                              single-page dashboard
```

### Why the clock is client-driven

The browser owns the simulation clock, the staged queue, and the playback
controls. The server stays focused on matching, persistence, and telemetry.
This keeps the demo simple and makes pause/step/speed trivial. The server
re-validates every order it receives.

When the clock catches up with an in-flight order it is clamped to that
order's timestamp, so a high speed multiplier never makes the displayed time
run ahead of the orders that were actually processed. Effective throughput is
therefore bounded by the WebSocket + database round-trip.

---

## Data structures

`library/engine.py` is pure Python with no Django imports.

| Structure | Key | Purpose |
|---|---|---|
| Buy heap (max) | `(-price, timestamp, sequence, order_id)` | Highest bid at the root |
| Sell heap (min) | `(price, timestamp, sequence, order_id)` | Lowest ask at the root |
| Staging heap (browser) | `(timestamp, row_number)` | Earliest order at the root |

- `heapq` is a min-heap, so buys negate the price.
- `sequence` is unique, so heap comparisons never fall through to order objects.
- Peek is O(1); push/pop are O(log n); matching `k` resting orders is
  O(k log n). Snapshots bucket the heap by price, which is O(n log n) per
  acknowledgement and intentionally simple for a teaching project.

Each resource gets its own `OrderBook`, so one resource's top-of-book can never
block matching on another resource.

---

## Quick start

### 1. Prerequisites

- Python **3.12+**
- MySQL 8 (the default), or SQLite for the simplest setup

### 2. Create the virtual environment

PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Bash:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Create `.env`

```powershell
Copy-Item .env.example .env
```

Bash:

```bash
cp .env.example .env
```

Generate a secret key and put it in `DJANGO_SECRET_KEY`:

```bash
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
```

For the default MySQL setup, create the database once:

```sql
CREATE DATABASE resource_exchange CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

To use SQLite instead, set these in `.env`:

```env
DB_ENGINE=django.db.backends.sqlite3
DB_NAME=db.sqlite3
```

### 4. Migrate and generate sample data

```bash
python manage.py migrate
python manage.py generate_sample_orders --rows 240
```

The sample is written to `static/sample/sample_orders.xlsx` and is also linked
from the dashboard. Options:

```bash
python manage.py generate_sample_orders --rows 500 --seed 11 --resources RICE,STEEL,COPPER
```

### 5. Run

```bash
python manage.py runserver
```

Open <http://127.0.0.1:8000/>.

`daphne` is first in `INSTALLED_APPS`, so Django's `runserver` serves the ASGI
application and the WebSocket endpoint in the same process.

### 6. Tests

```bash
python manage.py test
```

The suite covers the matching engine, price-time priority, per-resource
isolation, partial fills, persistence, the dashboard/health views, and a full
WebSocket start → order → finish → reset flow.

---

## Excel format

The first sheet is read; the header row is required. Column order does not
matter and names are case-insensitive.

| timestamp | customer_code | resource | side | quantity | price |
|---|---|---|---|---|---|
| 2026-11-26 09:15:00.250 | C-001 | RICE | BUY | 20 | 101.25 |
| 2026-11-26 09:15:01.000 | C-002 | RICE | SELL | 10 | 101.50 |

- **timestamp** — Excel date, ISO datetime, `YYYY-MM-DD HH:MM:SS`, or
  `HH:MM:SS.mmm` (combined with the dashboard's session date). Required.
- **customer_code** — optional; falls back to `C-<row>`.
- **resource** — optional only if the dashboard's *Default resource* field is
  set. Names are uppercased.
- **side** — `BUY` / `B` / `BID`, or `SELL` / `S` / `ASK` / `OFFER`.
- **quantity** — positive whole number.
- **price** — positive number; currency symbols and commas are stripped.

Common aliases are accepted (`time`, `user_id`, `symbol`, `qty`, `rate`, etc.).
Invalid rows are reported with their Excel row numbers, and the Run button
stays disabled until the file is fixed.

---

## Dashboard controls

| Control | Action |
|---|---|
| **Run** | Reset the server books, create a run, and start streaming |
| **Pause / Resume** | Freeze or resume the simulation clock |
| **Step** | Pause and send exactly one due order |
| **Reset** | Clear the current run and re-stage the same file |
| **0.5x / 1x / 4x / 20x** | Simulation speed multiplier |
| **Ladder / Heap tree** | Switch the order-book visualisation |
| **Resource selector** | Show a cached book, or request it from the server |
| `Space` | Start, pause, or resume |
| `S` | Step one order |
| `R` | Reset |

The **Heap internals** panel shows the raw heap arrays in root-first order.
Bids display their negated heap key (e.g. `(-143.15 #231 54)`) so the max-heap
trick is visible.

---

## WebSocket protocol

Endpoint: `ws://<host>/ws/exchange/`

Client → server:

```json
{"type": "start", "file_name": "orders.xlsx", "total_rows": 240}
{"type": "order", "row": 12, "order": {
  "customer_code": "C-001", "resource": "RICE", "side": "BUY",
  "quantity": 20, "price": 101.25,
  "timestamp": "2026-11-26T09:15:01.250Z"}}
{"type": "book", "resource": "RICE"}
{"type": "finish"}
{"type": "reset"}
{"type": "ping"}
```

Server → client:

```json
{"type": "connected", "service": "Resource Exchange", "telemetry_interval_ms": 500}
{"type": "run_started", "run": {"id": 1, "total_rows": 240, "status": "RUNNING"}}
{"type": "ack", "row": 12,
 "order": {"id": 42, "status": "FILLED", "remaining_quantity": 0},
 "trades": [{"buy_order_id": 42, "sell_order_id": 41, "quantity": 20,
             "price": 101.25, "amount": 2025.0}],
 "book": {"resource": "RICE", "bids": [], "asks": [], "best_bid": null,
          "best_ask": 101.5, "spread": null, "last_trade": 101.25},
 "heap": {"resource": "RICE", "bids": [], "asks": []},
 "metrics": {"elapsed_ms": 0.05, "pushes": 1, "pops": 1, "cumulative": {}},
 "run": {"processed_rows": 12}}
{"type": "telemetry", "rss_mb": 84.5, "py_current_mb": 5.6, "py_peak_mb": 5.7,
 "cpu_percent": 3.0, "orders": 240, "trades": 215, "volume": 3473,
 "match_ms_avg": 0.06, "heap_ops": 268, "book_orders": 11, "books": {}}
{"type": "run_finished", "run": {"status": "COMPLETED"}}
{"type": "error", "row": 12, "message": "quantity must be a positive integer"}
```

---

## Project layout

```
Resource-Exchange/
├── manage.py
├── requirements.txt
├── .env.example
├── resource_exchange/          # Django project config (settings, ASGI, URLs)
├── exchange/                   # Django app
│   ├── consumers.py            # Channels consumer
│   ├── services.py             # matching + persistence + telemetry glue
│   ├── telemetry.py            # psutil / tracemalloc snapshots
│   ├── models.py               # Run, Resource, Order, Trade
│   ├── tests/                  # engine, service, view, WebSocket tests
│   └── management/commands/    # generate_sample_orders
├── library/engine.py           # pure-Python per-resource order books
├── templates/                  # base + dashboard
├── static/
│   ├── css/app.css
│   ├── js/                     # state, heap, excel, socket, charts, render, app
│   ├── favicon.svg
│   └── sample/sample_orders.xlsx
└── .venv/                      # local only, ignored
```

---

## Notes and limitations

- The demo runs **one active simulation** at a time, uses an in-memory channel
  layer, and keeps books in a single Daphne process. Scale-out would need a
  shared channel layer and session-scoped books.
- Orders, fills, and trades are persisted, but the in-memory books are rebuilt
  empty on server restart. Reset/replay is the intended demo flow.
- **PyMySQL** is used as the MySQL driver. On this Windows machine the native
  `mysqlclient` DLL is blocked by an Application Control policy;
  `resource_exchange/__init__.py` calls `pymysql.install_as_MySQLdb()`. On
  another machine you can switch to `mysqlclient` if you prefer.
- At 20x the browser may spend more time waiting for acknowledgements than
  advancing the clock. That is expected: the clock is clamped to the in-flight
  order so the displayed time remains truthful. Use 1x/4x for a smoother visual
  replay, or SQLite to reduce database round-trips.
- This is a teaching/demo project, not production trading software. There is no
  authentication, rate limiting, or multi-worker coordination.
