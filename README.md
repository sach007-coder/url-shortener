# URL Shortener

A production-style URL shortener backend in **FastAPI + PostgreSQL + Redis**. Shortening a link is
the easy part; the interesting parts are **fast redirects** (Redis cache-aside), **async click
analytics** (Redis Streams + a batching worker), **rate limiting**, and **measured performance**.

**Result:** with the Redis cache, redirects hold **p99 ≈ 10 ms at 1,000 req/s** on a laptop,
vs. **p99 ≈ 60 ms** reading Postgres directly — about **5× better tail latency**
([details](#performance)).

## Architecture

```mermaid
flowchart LR
    C[Client] -->|GET /code| API[FastAPI API]
    API -->|1. lookup| R[(Redis<br/>link cache · rate limits)]
    API -->|2. on miss| PG[(PostgreSQL<br/>users · links · clicks)]
    API -.->|3. after response:<br/>XADD click event| S[[Redis Stream<br/>clicks]]
    S -->|XREADGROUP<br/>batches of ≤500| W[Worker]
    W -->|bulk INSERT| PG
```

**Redirect path (`GET /{code}`):** Redis lookup → on a miss, read Postgres and cache for 24 h →
return **302**. The click event is pushed to the stream *after* the response is sent, so analytics
never adds latency to a redirect, and a Redis failure never breaks one (it falls back to Postgres).

**Analytics path:** the worker reads the stream through a consumer group, bulk-inserts each batch,
and acknowledges entries only after the database commit — a crash means redelivery, not data loss.

## Features

- Shorten URLs, with optional **custom alias** and **expiry** (expired links return **410 Gone**)
- **302 redirects** served from the Redis cache
- **Click analytics:** total clicks, clicks per day, top referrers, device split
- **JWT auth** (bcrypt-hashed passwords); list and delete your links; owner-only stats
- **Rate limiting** on link creation: fixed window in Redis, per user (or per IP if anonymous)
- **QR code** PNG for every link
- Health check covering Postgres and Redis; OpenAPI docs at `/docs`

## API

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/api/auth/register` | – | Create account |
| POST | `/api/auth/login` | – | Get a JWT |
| POST | `/api/links` | optional | Create short link (`url`, `custom_alias?`, `expires_at?`) |
| GET | `/api/links` | required | List my links (`page`, `size`) |
| DELETE | `/api/links/{code}` | required | Delete my link (also evicts it from the cache) |
| GET | `/api/links/{code}/stats` | required | Click analytics (`days`, default 30) |
| GET | `/api/links/{code}/qr` | – | QR code PNG |
| GET | `/{code}` | – | Redirect (302) |
| GET | `/health` | – | Health check (DB + Redis) |

```bash
curl -X POST localhost:8000/api/links -H 'Content-Type: application/json' \
     -d '{"url": "https://example.com/some/long/path"}'
# {"code":"aZ3kQ9x","short_url":"http://localhost:8000/aZ3kQ9x", ...}
```

## Design decisions and trade-offs

- **302, not 301.** Browsers cache 301s permanently, so repeat visits would skip the server and
  never be counted. 302 costs a round trip per click but keeps analytics accurate.
- **7-character random base62 codes** (62⁷ ≈ 3.5 trillion), generated with `secrets`. The
  alternative, base62 of an auto-increment ID, never collides but makes links **enumerable** (anyone
  can walk `/1`, `/2`, …). Random codes rely on the `UNIQUE` index: insert, and on a conflict retry
  with a new code — no check-then-insert race.
- **Cache-aside with a 24 h TTL.** Only links that are actually visited take up memory. Deleting a
  link evicts it from the cache immediately. Expiry is checked on every request, so a cached link
  still returns 410 the moment it expires. Redis errors are treated as cache misses.
- **Analytics are asynchronous and batched.** Writing a row per redirect would put Postgres on the
  hot path; instead clicks go to a capped Redis Stream and the worker inserts up to 500 per
  statement. Delivery is *at-least-once*: a crash between commit and ack can count a batch twice.
- **Fixed-window rate limiting** (`INCR` + `EXPIRE` in one transaction). Simple and cheap, but a
  client can send up to 2× the limit across a window boundary; a sliding window would fix that at
  the cost of more Redis work. If Redis is down the limiter fails open rather than blocking users.
- **Not found vs. not yours.** Someone else's link returns 404, not 403, so codes can't be probed
  for ownership. Anonymous links have no owner, so their stats are not available to anyone.

## Performance

Load test: [k6](https://k6.io) at a **constant 1,000 redirects/s for 60 s** (~60,000 requests)
against 200 links, random code per request, redirects not followed. Single uvicorn worker, all
services in Docker Desktop on an Apple M2 (8 CPUs, 4 GB RAM for Docker). Two runs per mode:

| Redis cache | p50 | p95 | p99 | max | Errors |
|---|---|---|---|---|---|
| **On** | 0.34–0.37 ms | 0.52–0.62 ms | **9.7–12.8 ms** | 59–107 ms | 0% |
| **Off** (Postgres only) | 0.68–0.73 ms | 2.8–3.4 ms | **57.7–66.0 ms** | 119–172 ms | 0% |

- The cache halves the median, but the real win is the **tail: p99 is ~5× lower**. Without the
  cache, every request needs a pooled Postgres connection, and bursts queue up behind the pool.
- The target **p99 < 15 ms at ~1,000 req/s is met** with the cache on.
- The worker kept up: batches were full (500 events), with **0 pending and 0 lag** on the
  consumer group after the run.

Reproduce:

```bash
loadtest/run.sh on    # cache on
loadtest/run.sh off   # cache off (CACHE_ENABLED=false)
```

The script restarts the API with a raised rate limit (the test creates 200 links), and writes
k6 summaries to `loadtest/results/`. Restore normal settings afterwards with
`docker compose up -d --force-recreate api`.

## Running locally

Requires Docker.

```bash
cp .env.example .env                                   # then set JWT_SECRET
docker compose up -d                                   # api, worker, postgres, redis
docker compose exec api alembic upgrade head           # create tables
open http://localhost:8000/docs
```

Development:

```bash
docker compose exec api pytest              # tests (uses a separate test DB and Redis DB 15)
docker compose exec api ruff check .        # lint
docker compose exec api ruff format .       # format
docker compose exec api mypy app worker     # type-check (strict)
docker compose restart api                  # pick up code changes
```

## Testing and CI

56 tests (unit + integration against real Postgres and Redis) cover every endpoint and the
failure modes that matter: code collisions, expiry, cache invalidation, Redis being down on the
redirect path, rate limits, ownership checks, malformed or orphaned click events, and the worker
recovering after Redis loses its stream.

GitHub Actions ([`ci.yml`](.github/workflows/ci.yml)) runs on every push and pull request:
ruff (lint + format), mypy (strict), migrations (`alembic upgrade head` + `alembic check` to catch
models drifting from migrations), pytest, and a production Docker build.

## Deployment

[`render.yaml`](render.yaml) deploys for free: the API on Render's free web service, Postgres on
Neon, Redis on Redis Cloud. Free hosts have no background-worker tier, so `RUN_WORKER_IN_API=true`
runs the click consumer as a task inside the API process (locally it stays a separate container).
Migrations run on boot. Hosted `postgres://` URLs (including Neon's `sslmode` options) are
converted for the async driver automatically.

1. Create a Neon database and a Redis Cloud database; copy both URLs.
2. On Render: **New → Blueprint**, pick this repo, paste the two URLs when prompted.

Note: the free instance sleeps after ~15 min idle (first request then takes ~30–60 s), so the
performance numbers above come from the local setup, not the free host.

## Project structure

```
app/
  main.py            FastAPI app, lifespan, /health
  config.py          settings from environment variables
  core/security.py   JWT + bcrypt, auth dependencies
  models/            SQLAlchemy models: users, links, clicks
  schemas/           Pydantic request/response models
  routers/           auth, links (+ QR), stats, redirect — thin, call services
  services/          link logic, cache, codegen, rate limit, click publishing, stats, QR
worker/consumer.py   Redis Stream consumer, batch insert into clicks
migrations/          Alembic
tests/               unit/ and integration/
loadtest/            k6 script and runner
```

## Known limitations

- Country is not recorded yet (would need a GeoIP database).
- Device type is a simple user-agent match, not a full parser.
- No refresh tokens or logout; access tokens expire after 60 minutes.
- Behind Render's proxy, anonymous clients can spoof `X-Forwarded-For` to dodge the per-IP limit
  (logged-in users are limited per account).
