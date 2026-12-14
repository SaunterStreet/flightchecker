# ✈️ FlightChecker

[![CI](https://github.com/SaunterStreet/flightchecker/actions/workflows/ci.yml/badge.svg)](https://github.com/SaunterStreet/flightchecker/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12-blue)
![License](https://img.shields.io/badge/license-MIT-green)

A Telegram bot that finds **cheap multi-ticket flight routes** that regular
aggregators miss, and alerts you when the price drops.

I built it for a real trip: **Samara (KUF) → Da Nang (DAD)** has no direct
flights and the "official" connections are expensive. Booking 2–4 separate
tickets through hubs (Moscow, Tashkent, Dubai, Chengdu, Bangkok, Ho Chi Minh…)
is often much cheaper. This technique is called *virtual interlining*.

```
NEW LOWEST PRICE

✈️ Samara ➔ Moscow (SVO) ➔ Chengdu (TFU) ➔ Da Nang
💰 ~29,980 RUB ($300)
⏳ 46h total · layovers: 15h in SVO, 15h in TFU
📅 Departs 2027-03-10 13:00 UTC
1. KUF ➔ SVO · Pobeda · 4,370 RUB
2. SVO ➔ TFU · Sichuan Airlines · 12,730 RUB
3. TFU ➔ DAD · Regional Carrier · 12,880 RUB
```

## Features

- **Route search over a graph of airports**: 1–4 separately booked tickets, with a
  minimum layover between tickets (default 5h, to re-check luggage and pass
  immigration) and a cap on total travel time.
- **Several data sources, merged**: Travelpayouts / Aviasales Data API (free,
  cached fares) and SerpApi Google Flights (live prices, paid quota). Without
  any keys a **demo provider** with deterministic prices runs the whole pipeline.
- **API quota protection**: tiered leg matrix (~150 airport pairs instead of
  ~270), per-pair caches, a daily SerpApi budget and stale-cache fallback on errors.
- **Prices in RUB and USD** with live exchange rates (cached, offline fallback).
- **No spam**: an alert only when a new lowest price appears; big drops are flagged.
- **Runtime settings from Telegram** (`/settings date 2027-03-10`), restricted to
  admins and persisted in SQLite across restarts.
- **Production setup**: multi-stage Docker image, non-root user, healthcheck
  endpoint, log rotation, CI (lint + tests + Docker build).

## How it works

```mermaid
flowchart LR
    S[Scheduler<br/>every 5 min] --> M[Monitor]
    U[Telegram user<br/>/check] --> B[Bot] --> M
    M --> G[GraphSearcher]
    G -->|~150 airport pairs<br/>in parallel| P[MultiProvider]
    P --> T[Travelpayouts]
    P --> SA[SerpApi]
    P --> D[Demo]
    G -->|DFS with layover<br/>and time limits| M
    M -->|price history| DB[(SQLite)]
    M -->|new low?| B -->|alert| U
```

1. **Collect legs.** Every allowed airport pair is queried concurrently. The
   matrix only goes "forward": origin → Russia/CIS hubs → Asian hubs → destination.
2. **Combine.** A depth-first search links flights into routes, rejecting
   connections that are too short or too long, revisits and routes over the time
   limit. The cheapest route is kept for each itinerary and date.
3. **Decide.** Prices are converted to RUB/USD, saved to history and compared with
   the all-time low. Only improvements are sent to subscribers.

## Quick start

```bash
cp .env.example .env        # set TELEGRAM_BOT_TOKEN (from @BotFather)
docker compose up -d --build
docker compose logs -f
```

Without flight API keys the bot uses demo prices, so it works out of the box.

Local development:

```bash
python3.12 -m venv .venv && source .venv/bin/activate
make install    # runtime + dev dependencies
make test       # pytest
make lint       # ruff
make run        # python -m app.main
```

## Bot commands

| Command | What it does |
|---|---|
| `/start` | Subscribe to price alerts |
| `/check` | Search right now and show the top routes |
| `/status` | Search parameters, last run, price history |
| `/settings` | Show settings; admins can change them: `date`, `flex`, `segments`, `min_layover`, `max_layover`, `drop` |
| `/stop` | Unsubscribe |

## Configuration

All settings come from environment variables; see [`.env.example`](.env.example).
The most important ones:

| Variable | Default | Meaning |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | — | Bot token, required |
| `ADMIN_IDS` | empty | Telegram user ids allowed to change settings |
| `TRAVELPAYOUTS_TOKEN`, `SERPAPI_KEY` | empty | Flight data sources (both optional) |
| `ORIGIN`, `DESTINATION` | `KUF`, `DAD` | IATA codes |
| `DEPART_DATE` | today + 30 days | Target departure date, `±SEARCH_DATE_FLEX_DAYS` |
| `MAX_SEGMENTS` | `4` | Max separate tickets |
| `MIN_CONNECT_HOURS` / `MAX_CONNECT_HOURS` | `5` / `20` | Allowed layover between tickets |
| `CHECK_INTERVAL_MINUTES` | `5` | How often to search |

## Project layout

```
app/
├── main.py          # wiring: providers, storage, scheduler, bot
├── config.py        # typed settings from env + validated runtime overrides
├── graph.py         # leg matrix + DFS route search
├── monitor.py       # search cycle and alert rules
├── bot.py           # aiogram v3 handlers
├── formatter.py     # Telegram HTML messages
├── currency.py      # FX rates with cache and fallback
├── storage.py       # SQLite (aiosqlite)
├── health.py        # GET /health for Docker
└── providers/       # Travelpayouts, SerpApi, Demo, MultiProvider
tests/               # unit and end-to-end tests on demo data
```

Adding a data source means subclassing `FlightProvider` and implementing
`search_one_way()`.

## Limitations

- Separate tickets carry risk: if the first flight is late, the next airline owes
  you nothing. The minimum layover reduces that risk but doesn't remove it.
- Travelpayouts prices are cached from real users' searches over the last 48h,
  so rare pairs may have no data.

## License

MIT
