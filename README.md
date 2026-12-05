# Resource Exchange

**Resource Exchange** is a session-based matching-engine lab and a synthetic
market-data workbench. Upload one order workbook, and the server matches every
order through price-time heaps once, writes a compact replay timeline, and
hands the browser a recording you can play, pause, scrub backwards, fast
forward, and replay like a soundtrack.

It is a data-structures demonstration first. The About page is a written
engineering report on why the exchange is built around heaps.

- Home: `/`
- Sessions: `/sessions/`
- Session player: `/session/<id>/`
- Order tool: `/tool/`
- Heap report: `/about/`

---

## What a session is

A **session** is one workbook run.

1. **Upload.** Drop an `.xlsx` with `timestamp`, `customer_code`, `resource`,
   `side`, `quantity`, and `price` columns. The server stores it under
   `media/sessions/<id>/source.xlsx`.
2. **Process.** A background worker parses every row, matches the whole file
   with the same per-resource buy max-heap / sell min-heap engine used
   everywhere in this project, and records each order's outcome.
3. **Persist.** Orders and trades are bulk-inserted into the database. A
   compact `timeline.jsonl` and an `analysis.json` are written next to the
   source workbook.
4. **Play.** The session page streams the timeline with a `ReadableStream` and
   replays it locally. Seeking backwards resets the browser heaps and replays
   the event log up to the target, so rewind is exact and needs no server
   round trip per order. A small WebSocket at `/ws/sessions/<id>/` pushes
   processing progress while the workbook is being built.
5. **Analyse.** The Analytics tab reports the complete session: KPI summary,
   Market Map, latency percentiles, heap operations, process memory, and Excel
   exports.

Processing is deliberately separate from playback. A 100,000-row workbook does
not become 100,000 WebSocket messages or 100,000 database round trips; it
becomes one batch job and one replay file.

---

## Features

- **Session library.** Upload workbooks, watch processing progress, and reopen
  any ready session.
- **Transport controls.** Play/pause, previous/next order, jump to start/end,
  scrub, and 0.5x–60x speed.
- **Replayed order book.** Ladder, heap tree, and raw heap arrays rebuilt in
  the browser from the timeline.
- **Progressive Market Map.** Candles, volume heatmap, and buy/sell volume
  bars up to the current replay position.
- **Complete analytics.** Fill rate, volume, latency percentiles, heap
  operations, process RSS / Python heap / CPU / threads, and per-resource
  tables.
- **Exports.** Source workbook, every trade, and the analytics report as Excel
  files.
- **Order tool.** Generate 1–250k synthetic orders with participant profiles,
  bursty arrivals, volatility regimes, price shocks, and reproducible seeds.
- **Light/dark theme** and a field guide behind the small “i” buttons.

---

## Architecture

```
 Order workbook (.xlsx)
        │
        ▼
 parse_workbook (openpyxl, server)
        │
        ▼
 analyze_orders ── ExchangeEngine ── per-resource heaps
        │                 ├─ buy max-heap
        │                 └─ sell min-heap
        │
        ├── timeline.jsonl   one compact event per order
        ├── analysis.json    KPI summary, Market Map, report
        └── bulk_create      Order + Trade rows (batched)
        │
        ▼
 Session status: PROCESSING → READY
        │
        ▼
 Browser session player
        ├─ streams timeline.jsonl
        ├── /ws/sessions/<id>/ pushes processing progress
        ├─ rebuilds heaps + Market Map locally
        └─ transport bar: play / pause / seek / replay
```

### Why the replay file

The expensive part is parsing and matching. Once that is done, replay is just
state application: a new resting order is a heap push, a fill is a pop or a
quantity decrement, and a trade updates the tape and Market Map. The browser
can apply that log thousands of times per second, so seeking and replaying are
cheap.

The raw orders and trades are still persisted relationally for history and
exports. The session pipeline uses `bulk_create` in batches instead of one
query per order.

---

## Data structures

`library/engine.py` is pure Python with no Django imports.

| Structure | Key | Purpose |
|---|---|---|
| Buy heap (max) | `(-price, timestamp, sequence, order_id)` | Highest bid at the root |
| Sell heap (min) | `(price, timestamp, sequence, order_id)` | Lowest ask at the root |
| Browser replay heaps | same keys, JavaScript | Seekable visual book |
| Market buckets | adaptive time buckets | OHLC, heat, buy/sell volume |

- `heapq` is a min-heap, so buys negate the price.
- `sequence` is unique, so heap comparisons never fall through to order objects.
- Peek is O(1); push/pop are O(log n); matching `k` resting orders is
  O(k log n).
- Each resource gets its own `OrderBook`, so one resource's top-of-book cannot
  block matching on another.
- Batch analysis passes `build_snapshot=False` to skip the O(n log n) book
  snapshot that replay does not need.

The About page (`/about/`) contains the full report: what a trade is in this
system, the heap diagram, the matching loop, a worst-case comparison against
sorted/unsorted arrays, hash maps, and balanced trees, and the per-resource bug
that motivated the book map.

---

## Quick start

### 1. Prerequisites

- Python **3.12+**
- MySQL 8 (the default), or SQLite for the simplest setup

### 2. Virtual environment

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

### 3. Environment

```powershell
Copy-Item .env.example .env
```

```bash
cp .env.example .env
```

Generate a secret key and put it in `DJANGO_SECRET_KEY`:

```bash
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
```

For MySQL, create the database once:

```sql
CREATE DATABASE resource_exchange CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

For SQLite, set these in `.env`:

```env
DB_ENGINE=django.db.backends.sqlite3
DB_NAME=db.sqlite3
```

### 4. Migrate and sample data

```bash
python manage.py migrate
python manage.py generate_sample_orders --rows 240
```

The sample is written to `static/sample/sample_orders.xlsx` and linked from the
session library. The order tool generates its own workbooks.

### 5. Run

```bash
python manage.py runserver
```

Open <http://127.0.0.1:8000/>. `daphne` is first in `INSTALLED_APPS`, so
`runserver` serves the ASGI application. The timeline is an ordinary streaming
HTTP response; `/ws/sessions/<id>/` is the only WebSocket endpoint and carries
processing progress.

### 6. Tests

```bash
python manage.py test --noinput
```

The suite covers the matching engine, price-time priority, per-resource
isolation, partial fills, workbook generation and parsing, analysis and replay
timeline shape, session processing and persistence, API uploads and
from-tool-job handoff, exports, the progress WebSocket, and the site pages.
Session tests process inline (`EXCHANGE_SESSION_SYNC=True`) so they do not
depend on a worker thread finishing before the assertion.

---

## Workbook format

The first sheet is read; the header row is required. Column order does not
matter and names are case-insensitive.

| timestamp | customer_code | resource | side | quantity | price |
|---|---|---|---|---|---|
| 2026-11-26 09:15:00.250 | C-001 | RICE | BUY | 20 | 101.25 |
| 2026-11-26 09:15:01.000 | C-002 | RICE | SELL | 10 | 101.50 |

- **timestamp** — Excel date, ISO datetime, `YYYY-MM-DD HH:MM:SS`, or
  `HH:MM:SS.mmm` (combined with the session date). Required.
- **customer_code** — optional; falls back to `C-<row>`. Up to 255 characters
  (long account keys and email-style identifiers are supported).
- **resource** — optional only if a default resource is supplied. Names are
  uppercased; up to 255 characters.
- **side** — `BUY` / `B` / `BID`, or `SELL` / `S` / `ASK` / `OFFER`.
- **quantity** — positive whole number.
- **price** — positive number; currency symbols and commas are stripped.

Common aliases are accepted (`time`, `order_date`, `user_id`, `participant`,
`symbol`, `product`, `qty`, `order_side`, `rate`, etc.). Invalid rows fail the
session with their workbook row numbers. Both the session library card and the
failed session page show the recorded error details, so a malformed file does
not have to be guessed at.

---

## Pages

### `/` — Home

Explains the session model, links to the session library and order tool, shows
aggregate counts and recent sessions, and links to the heap engineering report.

### `/sessions/` — Session library

Upload an `.xlsx` (with optional name, default resource, and session date) and
watch processing progress. Processing sessions poll their status endpoint and
update in place; a completed session opens in the player.

### `/session/<id>/` — Session player

- **Replay tab:** transport bar, “last order” card, next-up queue, order book,
  playback stats, trade tape, and heap internals.
- **Analytics tab:** KPI tiles, the full-session Market Map, the report with
  charts, and export links.

Transport controls:

| Control | Action |
|---|---|
| Play / pause | `Space` |
| Stop (pause + return to start) | the stop button |
| Previous / next order | `←` / `→` |
| Jump to start / end | `Home` / `End` |
| Scrub | drag the timeline |
| Speed | 0.5x, 1x, 4x, 20x, 60x |

The clock is wall-clock time from the workbook. Seeking backwards replays the
event log from zero; the browser heaps and Market Map are rebuilt exactly.

### `/tool/` — Order tool

Generate a real `.xlsx` with:

- presets: balanced, volatile open, illiquid book, bursty event
- total orders, simulated duration, start time, seed
- resources and base prices, tick size, volatility, arrival model
- buy bias, aggressive share, round-number bias, cross-resource correlation
- order-size median and sigma
- market-maker / retail / institution mix

**Generate & open session** runs the generator, then hands the workbook to the
session processor and opens the player. **Workbook only** just downloads the
`.xlsx`.

### `/about/` — The heap report

The long-form data-structures write-up, including the price-time matching loop,
complexity comparison, per-resource isolation, and where to see each piece in
the UI.

---

## Session timeline format

`timeline.jsonl` is newline-delimited JSON.

Line 1 is the header:

```json
{"type":"session","version":1,"file_name":"orders.xlsx",
 "resources":["RICE","STEEL"],"customers":["C-001","C-002"],
 "start_ms":1764148500000,"end_ms":1764148530000,"order_count":240}
```

Every subsequent line is one order:

```json
[1764148500250, 0, 0, 1, 20, 101.25, 6, 14,
 [[12, 13, 6, 100.25]]]
```

| Index | Meaning |
|---|---|
| 0 | wall-clock time in milliseconds |
| 1 | customer index into the header codebook |
| 2 | resource index into the header codebook |
| 3 | 1 = BUY, 0 = SELL |
| 4 | order quantity |
| 5 | limit price |
| 6 | executed quantity |
| 7 | remaining quantity after matching |
| 8 | fills: `[buySequence, sellSequence, quantity, price]` |

Sequence numbers are 1-based positions in the timeline. They are the ids shown
in the player, heap tree, and trade tape.

---

## HTTP API

| Method | URL | Purpose |
|---|---|---|
| GET | `/` | Home |
| GET | `/sessions/` | Session library |
| GET | `/session/<id>/` | Player + analytics |
| GET | `/tool/` | Order generator |
| GET | `/about/` | Heap report |
| POST | `/api/sessions/` | Upload a workbook and start processing |
| POST | `/api/sessions/from-job/` | Create a session from a generated tool workbook |
| GET | `/api/sessions/<id>/status/` | Processing status JSON |
| GET | `/api/sessions/<id>/timeline/` | Stream `timeline.jsonl` |
| GET | `/api/sessions/<id>/analysis/` | Full analysis JSON |
| GET | `/api/sessions/<id>/source.xlsx` | Source workbook |
| GET | `/api/sessions/<id>/trades.xlsx` | All trades |
| GET | `/api/sessions/<id>/report.xlsx` | Analytics report |
| WS | `/ws/sessions/<id>/` | Live processing progress |
| POST | `/api/tool/jobs/` | Start workbook generation |
| GET | `/api/tool/jobs/<id>/` | Generation status |
| GET | `/api/tool/jobs/<id>/orders.xlsx` | Generated workbook |
| POST | `/api/tool/jobs/<id>/cancel/` | Cancel generation |
| GET | `/health/` | Health check |

---

## Project layout

```
Resource-Exchange/
├── manage.py
├── requirements.txt
├── .env.example
├── resource_exchange/          # Django config (settings, ASGI, URLs)
├── exchange/
│   ├── models.py               # Session, Order, Trade, Resource, TelemetrySample
│   ├── sessions.py             # parse → match → timeline → bulk save → report
│   ├── views.py                # pages + session/tool APIs
│   ├── urls.py
│   ├── consumers.py            # session progress WebSocket
│   ├── routing.py
│   ├── exports.py              # session trade/report exports
│   ├── telemetry.py            # psutil / tracemalloc process snapshots
│   ├── lab/
│   │   ├── generator.py        # synthetic orders + XlsxWriter workbook
│   │   ├── parser.py           # server-side workbook parser
│   │   ├── analysis.py         # in-memory matcher + aggregates + event_cb
│   │   ├── timing.py           # wall-clock timestamp helpers
│   │   ├── jobs.py             # generation jobs for /tool
│   │   └── presets.py
│   ├── tests/
│   └── management/commands/    # generate_sample_orders
├── library/engine.py           # pure-Python per-resource order books
├── templates/
│   ├── base.html
│   ├── partials/               # nav, toast, info modal
│   └── exchange/               # home, sessions, session, tool, about
├── static/
│   ├── css/                    # app, enhancements, pages, about
│   ├── js/
│   │   ├── replay.js           # browser heaps + timeline application
│   │   ├── session.js          # player controller
│   │   ├── sessions.js         # library + upload
│   │   ├── tool.js             # generator form
│   │   ├── bookview.js         # ladder/tree/raw-array renderers
│   │   ├── market.js           # Market Map canvas
│   │   ├── report.js           # analytics report renderer
│   │   └── ...
│   ├── favicon.svg
│   └── sample/sample_orders.xlsx
└── media/sessions/<id>/         # source.xlsx, timeline.jsonl, analysis.json
```

---

## Performance notes

Measured on the development machine with the current session pipeline:

| Measure | Result |
|---|---|
| 1,000 orders via `POST /api/sessions/` | **1.8–2.1 s** (parse 0.5 s · match 0.3 s · DB save 0.8 s) |
| 5,000 orders via `POST /api/sessions/` | **7.9 s** (parse 2.1 s · match 1.5 s · DB save 4.2 s) |
| 30,000 orders | roughly a minute, dominated by the relational save |
| 30,000-event timeline load in Chrome | ~2 s |

The pipeline is already batched end to end. It parses the workbook once, matches
it in one in-memory pass, writes the timeline in one pass, and writes orders and
trades with `bulk_create` in configurable batches (`EXCHANGE_SESSION_BATCH_SIZE`,
default 1,000). There are no per-order WebSocket messages or per-order database
round trips. For very large files the relational save dominates; the report
shows parse, matching, and DB-save timings separately.

The replay player only applies state, so seeking and replaying do not repeat
the matching work. `analyze_orders` intentionally calls
`build_snapshot=False`: a session player can rebuild the book from the event
log, so the matcher does not need to build a full snapshot per order.

---

## Notes and limitations

- Sessions are processed in a background thread inside the Django process.
  For production workloads, use a real worker queue.
- The application is a single-process demo using the in-memory Channels layer.
  Uploaded files, timelines, analysis files, and the database are the durable
  state; processing progress itself is not resumable after a hard restart.
  Scale-out would need a shared channel layer and a real worker queue.
- Old live runs from earlier versions are preserved by the rename migration
  but marked `FAILED` / `stage="legacy"` because they have no replay timeline.
  They are hidden from the session library but remain visible in Django admin
  (where the `stage` column distinguishes them). They are not current uploads.
- Workbooks may contain up to `EXCHANGE_SESSION_MAX_ORDERS` (default 250,000)
  orders and `EXCHANGE_SESSION_MAX_UPLOAD_MB` (default 50 MB).
- Session timelines, analysis JSON, status responses, and the player HTML are
  sent with `Cache-Control: no-store`. Static JS/CSS URLs carry an
  `ASSET_VERSION` token, so an update does not leave a browser using a stale
  player or a cached timeline.
- Session timestamps are treated as wall-clock values and displayed with UTC
  getters, so the player shows exactly what the workbook contains on any
  machine.
- There is no authentication, rate limiting, settlement, margin, cancellation
  flow, or market-order type. The generator emits limit orders only.
- This is a teaching/demo project, not production trading software.

---

## Author

**Abhimanyu Lad** — [LinkedIn](https://www.linkedin.com/in/abhimanyu-lad/)

The About page is the project’s engineering report: what a trade means here,
why the matching engine is two heaps, how a trade is executed, and what the
same system would cost with a sorted array, an unsorted list, a hash map, or a
balanced tree instead.
