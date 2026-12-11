<p align="center"><img src="docs/logo.svg" width="360" alt="EventHub"></p>

# EventHub

REST API and web UI for managing technical conferences: events, tracks, sessions, speakers and attendee registration.
Built with **Django 5.1+, Django REST Framework, PostgreSQL and JWT authentication**.

[![CI](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)

## Highlights

- **Correctness enforced in the database, not just in Python.** Session overlaps within a track are rejected by a PostgreSQL
  `EXCLUDE` constraint; duplicate registrations by a `UNIQUE` constraint; date/capacity sanity by `CHECK` constraints.
  The API validates first (clear 400/409 messages) and the database is the last line of defence against races.
- **No overbooking under concurrency.** Registration locks the event row (`SELECT ... FOR UPDATE`) inside a transaction.
  The test suite hammers it with real threads (12 users racing for 3 seats ⇒ exactly 3 succeed).
- **A web UI** (Django templates + Tailwind) for attendees and organizers, sharing the API's visibility and registration rules.
- **Role-based permissions** with object-level ownership checks, plus draft/cancelled events hidden from outsiders.
- **Production hygiene:** rate limiting, request-id access logging, OpenAPI docs, Docker, CI with a coverage gate.

## Live demo

A running instance is available at **https://eventhub.xyzgamingstore.com** (login accounts are listed under
[Demo data](#demo-data)). It is served from my own machine through a Cloudflare Tunnel, so it is only reachable while
that machine is online. If the page does not load, run the project locally with the [Quick start](#quick-start-docker) steps below; the
[demo video](https://youtu.be/g-j_nLuROW8) walks through the same features.

## Screenshots

| Events: search, mini calendar and map | Event detail and schedule |
|---|---|
| ![Events page](docs/screenshots/events.png) | ![Event detail](docs/screenshots/event-detail.png) |
| **Monthly calendar** | **Organizer: My events** |
| ![Calendar](docs/screenshots/calendar.png) | ![My events](docs/screenshots/my-events.png) |
| **Organizer: edit event** | **API docs (Swagger UI)** |
| ![Edit event form](docs/screenshots/event-form.png) | ![Swagger UI](docs/screenshots/api-docs.png) |

**Draft with AI (optional, needs `OPENROUTER_API_KEY`)**

![AI draft filling the create-event form](docs/screenshots/ai-draft.png)

## Quick start (Docker)

```bash
cp .env.example .env
docker compose up --build
```

| URL | What |
|---|---|
| http://localhost:8000/ | Web UI |
| http://localhost:8000/api/docs/ | Swagger UI (interactive, supports Bearer auth) |
| http://localhost:8000/api/schema/ | OpenAPI 3 schema |
| http://localhost:8000/admin/ | Django admin |
| http://localhost:8000/health/ | Health check |

Migrations run automatically on container start (`entrypoint.sh`).

### Demo data

```bash
docker compose exec web python manage.py seed_demo           # safe to run repeatedly
docker compose exec web python manage.py seed_demo --reset   # delete demo data, then re-create it
```

This creates `organizer` and `attendee1` to `attendee5` (password `demo12345`), several events with tracks, speakers and
sessions, a one-seat workshop (to try the "event full" rule), an almost-full meetup, a past event and a draft.
These credentials are public: **use them for local evaluation only**, never on a reachable server.

Make yourself an organizer (self-registration only ever creates attendees, see *Decisions*):

```bash
docker compose exec web python manage.py createsuperuser          # staff user, or:
docker compose exec web python manage.py shell -c \
  "from apps.accounts.models import User; User.objects.filter(username='YOU').update(role='organizer')"
```

## Local setup (without Docker)

Requires Python 3.12+ and PostgreSQL 14+.

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env        # set DATABASE_URL, e.g. postgres://user:pass@localhost:5432/eventhub
python manage.py migrate    # also enables the btree_gist extension (needs a role allowed to CREATE EXTENSION)
python manage.py runserver
```

### Environment variables

| Variable | Default | Description |
|---|---|---|
| `SECRET_KEY` | *(required)* | Django secret key; also signs JWTs (HS256), so use a random value of at least 32 characters |
| `DEBUG` | `False` | Debug mode |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated |
| `DATABASE_URL` | *(required)* | e.g. `postgres://user:pass@host:5432/db` |
| `DJANGO_SETTINGS_MODULE` | `config.settings.dev` | `dev` / `prod` / `test` |
| `JWT_ACCESS_MINUTES` / `JWT_REFRESH_DAYS` | `15` / `7` | Token lifetimes |
| `THROTTLE_ANON` / `THROTTLE_USER` / `THROTTLE_AUTH` | `60/min` / `240/min` / `10/min` | Rate limits |
| `LOG_LEVEL` | `INFO` | Level of the `apps` logger |
| `CSRF_TRUSTED_ORIGINS` | *(empty)* | Comma-separated origins, needed for web forms behind an HTTPS proxy or tunnel |
| `BEHIND_PROXY` | `False` | Trust `X-Forwarded-Proto`; enable only behind a proxy that sets it |
| `OPENROUTER_API_KEY` | *(empty)* | Enables *Draft with AI* on the create-event page; empty hides it |
| `OPENROUTER_MODEL` / `AI_DRAFTS_PER_HOUR` | `openai/gpt-4o-mini` / `20` | Model used, and per-organizer hourly budget |

### Sharing a demo via Cloudflare Tunnel (optional)

Not needed to run the app. To let someone open a running local instance over HTTPS without deploying, start
the stack and expose port 8000 with [cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/):

```bash
cloudflared tunnel --url http://localhost:8000
```

A quick tunnel gets a random `*.trycloudflare.com` hostname, so allow it in `.env` and restart the `web` service:

```dotenv
ALLOWED_HOSTS=localhost,127.0.0.1,.trycloudflare.com
CSRF_TRUSTED_ORIGINS=https://*.trycloudflare.com
BEHIND_PROXY=True
```

`CSRF_TRUSTED_ORIGINS` lets the web forms (sign in, registration) submit over the tunnel, and `BEHIND_PROXY` makes
Django trust `X-Forwarded-Proto` so absolute URLs such as `.ics` links use `https`. The URL lives only as long as the
`cloudflared` process; for a stable address use a named tunnel with your own hostname instead of the wildcards above.

The live demo above uses a **named tunnel** routed to a subdomain instead of a quick tunnel:

```bash
cloudflared tunnel route dns <tunnel-name> eventhub.xyzgamingstore.com
cloudflared tunnel run --url http://localhost:8000 <tunnel-name>
```

```dotenv
ALLOWED_HOSTS=localhost,127.0.0.1,eventhub.xyzgamingstore.com
CSRF_TRUSTED_ORIGINS=https://eventhub.xyzgamingstore.com
BEHIND_PROXY=True
```

## Web UI

- **Attendees:** browse with *Upcoming / Today / This weekend / All* tabs plus search and city filter, view the schedule by
  track, sign up, reserve or cancel a seat, see *My registrations*, and download an event as an `.ics` calendar file. The events page has a mini calendar on wide screens: days with events are dotted, and picking one filters the list. Events with coordinates also appear on a map beside it (OpenStreetMap tiles are loaded from the visitor's browser).
  The search box suggests matching events as you type (`GET /events/suggest/`, same filters as the list, drafts stay hidden),
  the city filter applies as soon as it changes, and the header stays pinned while scrolling.
- **Calendar:** `/calendar/` shows a month at a time, with an agenda list that doubles as the small-screen view.
- **Organizers:** create and edit events, publish a draft in one click, manage tracks, sessions and speakers, and view
  attendee lists. Events can have an optional cover photo (JPG, PNG or WebP, up to 5 MB). Organizers can only manage their own events.
- **Draft with AI (optional):** with `OPENROUTER_API_KEY` set, the create-event page has a box where an organizer describes
  the event in a sentence; the model proposes title, description, venue, capacity and times, which fill the form for review
  (`POST /events/new/ai-draft/`, JSON, organizers only, nothing saved). Model output is clamped and validated, past dates and
  bad numbers are dropped, and the normal form validation still runs on save. Each organizer has an hourly budget, the
  provider call has a timeout, and failures show a plain message. It uses the standard library (no extra dependency) and
  tests mock the provider, so the suite never needs a key or network.
- **Small screens:** a sticky bar keeps the remaining seats and the register action in reach.

The compiled stylesheet (`apps/web/static/web/css/app.css`) is committed, so running the app needs no Node or build step.
After changing templates or form classes, rebuild it with the Tailwind v3 standalone CLI:

```bash
tailwindcss -c tailwind.config.js -i apps/web/static_src/input.css -o apps/web/static/web/css/app.css --minify
```

## API overview

Base path: **`/api/v1/`** (see *API versioning*). Full, always-current reference: **Swagger UI at `/api/docs/`**.

### Authentication

```bash
# 1. register (always creates an "attendee")
curl -X POST localhost:8000/api/v1/auth/register/ -H 'Content-Type: application/json' \
  -d '{"username":"ayu","email":"ayu@example.com","password":"Str0ng-Passw0rd!"}'

# 2. get tokens
curl -X POST localhost:8000/api/v1/auth/token/ -H 'Content-Type: application/json' \
  -d '{"username":"ayu","password":"Str0ng-Passw0rd!"}'
# => {"access": "...", "refresh": "..."}

# 3. call the API
curl localhost:8000/api/v1/auth/me/ -H 'Authorization: Bearer <access>'
```

### Endpoints

| Method | Path | Who | Description |
|---|---|---|---|
| POST | `/auth/register/` | anyone | Create attendee account |
| POST | `/auth/token/`, `/auth/token/refresh/` | anyone | Obtain / refresh JWT |
| GET | `/auth/me/` | user | Current user |
| GET | `/events/` | anyone | List events (published only for outsiders) |
| POST | `/events/` | organizer | Create event (caller becomes owner) |
| GET/PUT/PATCH/DELETE | `/events/{id}/` | read: anyone, write: owner/staff | Event detail |
| GET/POST | `/tracks/` | read: anyone, write: owner/staff | Tracks (`?event=`) |
| GET/PUT/PATCH/DELETE | `/tracks/{id}/` | owner/staff | |
| GET/POST/... | `/speakers/` | read: anyone, write: organizer | Speakers |
| GET/POST | `/sessions/` | read: anyone, write: event owner/staff | Sessions (`?event=&track=&speaker=`) |
| GET/PUT/PATCH/DELETE | `/sessions/{id}/` | owner/staff | |
| POST | `/events/{id}/register/` | user | Take a seat |
| DELETE | `/events/{id}/register/` | user | Cancel own registration |
| GET | `/events/{id}/attendees/` | event owner/staff | Attendee list |
| GET | `/me/registrations/` | user | My registrations (`?status=`) |

**Filtering / search / ordering** (all list endpoints): `?search=`, `?ordering=`, plus
events: `status, city, venue, organizer, start_after, start_before`; sessions: `event, track, speaker, start_after, start_before`.
Lists are paginated (`?page=`, 20 per page).

### Errors and status codes

| Code | Meaning | Example |
|---|---|---|
| 400 | Invalid input | `end_time` before `start_time`, session outside the event window, capacity < confirmed registrations |
| 401 | Missing/invalid token | |
| 403 | Authenticated but not allowed | attendee creating an event, editing someone else's event |
| 404 | Not found *or not visible* | draft events are 404 for outsiders (no information leak) |
| 409 | Conflicts with current state | overlapping session, double-booked speaker, event full, already registered, registration closed |
| 429 | Rate limited | includes a `Retry-After` header |

Error bodies are field-keyed for validation errors (`{"end_time": ["..."]}`) and `{"detail": "..."}` otherwise.
409 messages are specific (`This event is full.`, `You are already registered for this event.`,
`Overlaps with session 'X' (...) in track 'Y'.`). Every response includes an `X-Request-ID` header for tracing.

## Testing

```bash
pip install -r requirements-dev.txt
pytest                                  # runs against PostgreSQL (needs DATABASE_URL), prints coverage
pytest tests/test_concurrency.py        # race-condition tests only
pytest --cov-fail-under=90              # what CI enforces
```

With Docker: `docker compose exec web pip install -r requirements-dev.txt && docker compose exec web pytest`.

The suite (320+ tests) covers: auth flows, permissions, session conflicts and speaker double-booking, capacity, duplicate,
cancel and re-register rules, database constraints exercised through the ORM, the web UI, throttling, logging, a query-count
guard against N+1, and **multi-threaded race tests** against real PostgreSQL. pytest always uses `config.settings.test`.
Tests deliberately use PostgreSQL (not SQLite) because the core guarantees depend on `EXCLUDE` constraints and row locks.

## Project structure

```
config/            settings (base/dev/prod/test), root urls
apps/accounts/     custom User (role), register/JWT/me
apps/events/       Event, Track, Speaker, Session, scheduling rules (services.py), permissions, filters
apps/registrations/ Registration, capacity/duplicate logic (services.py), attendee endpoints
apps/web/          server-rendered UI: views, forms, templates, Tailwind CSS, .ics export
apps/common/       request-id logging + access-log middleware
tests/             pytest suite
docs/ERD.md        database schema diagram + constraints
```

## Decisions and assumptions

- **Roles.** `attendee` (default) and `organizer`. Self-registration can never create an organizer (prevents privilege
  escalation); an admin promotes users. Django `is_staff` users can manage everything.
- **Ownership.** Organizers can only modify events they own (and the tracks/sessions inside them). Speakers are a shared pool
  that any organizer can manage.
- **Visibility.** `draft` and `cancelled` events are visible only to their owner and staff.
- **Session rules.** A session must lie within its event's start/end; the track must belong to the same event; sessions in the
  same track cannot overlap (back-to-back is fine); a speaker cannot be in two overlapping sessions anywhere.
  Scheduling conflicts are **409**, malformed input is **400**.
- **Registration.** One seat per user per event. Cancelling frees the seat; re-registering reuses the same row (history is kept
  via `cancelled_at`). Registration is closed for non-published events and after the event ends.
- **Capacity.** Cannot be lowered below the number of confirmed registrations.
- **Times** are stored and returned in UTC (`USE_TZ=True`); clients send ISO-8601 with offset.
- **Django 5.1+** (the brief says 5.0+) because `CheckConstraint(condition=...)` is the non-deprecated spelling.
- **Concurrent scheduling.** Writes lock the affected track rows (in id order) so two requests for the same slot queue up
  instead of deadlocking inside the exclusion constraint. Speaker rows are locked the same way, then conflicts are re-checked.
- **Map.** Coordinates are optional and entered by the organizer (no geocoding service). The events page plots at most 200
  matching events; the public OpenStreetMap tile server suits a demo, and heavier traffic needs its own tile provider.
- **Web auth** uses Django sessions with CSRF protection; JWT is for the API.
- **Admin.** Registrations cannot be added or edited in Django admin (view and delete only), because that would bypass
  the capacity and duplicate rules.
- Waitlists, e-mail notifications and payment are out of scope.

## Known limitations

- Speaker double-booking is prevented in the API and web UI (row locks plus a re-check), not by a database constraint,
  so edits made through Django admin or the ORM skip that check.
- Rate limiting covers the API. The web login and sign-up forms are not throttled.
- The Docker setup is for local evaluation and runs Django's `runserver`. A real deployment should run `gunicorn` with
  `config.settings.prod` behind an HTTPS proxy.

- Cover photos live on local disk (`media/`) and are served by Django. Replaced files are not deleted, and a draft's
  photo is reachable by anyone who has its random URL.

## Third-party libraries (and why)

| Library | Why |
|---|---|
| `djangorestframework` | Required: API layer, serializers, permissions, throttling |
| `djangorestframework-simplejwt` | Required: standard, well-maintained JWT implementation (access/refresh) |
| `psycopg[binary]` | PostgreSQL driver (v3), needed for range types / `EXCLUDE` constraints via `django.contrib.postgres` |
| `django-environ` | 12-factor config from env vars / `.env`, incl. `DATABASE_URL` parsing |
| `django-filter` | Declarative filtering without hand-written query-param parsing |
| `drf-spectacular` | OpenAPI 3 schema + Swagger UI; schema is validated in CI |
| `gunicorn` | Production WSGI server (not used by the local Compose setup) |
| `Pillow` | Verifies that uploaded cover photos are real images (required by `ImageField`) |
| `whitenoise` | Serves static files from Django without a separate web server |
| Leaflet 1.9.4 (vendored, BSD-2) | Multi-marker map on the events page with OpenStreetMap tiles; no API key or CDN |
| Tailwind CSS (standalone CLI, build time only) | Utility-first styling without a Node toolchain |
| `pytest`, `pytest-django`, `pytest-cov` | Test runner, Django integration, coverage gate |
| `ruff` (CI only) | Fast linter/import sorter |

## Performance notes

- Seat counts use a single annotated query (`Count(..., filter=...)`) so event lists are O(1) queries; a test guards against N+1.
- `select_related`/`prefetch_related` on sessions, tracks and registrations.
- Targeted indexes for the hot paths (see `docs/ERD.md`).
- Conflict detection is a single indexed range query per track/speaker.

## Rate limiting

DRF throttling: anonymous per IP (`60/min`), authenticated per user (`240/min`), and a strict `auth` scope
(`10/min`) on register / token / refresh to slow credential stuffing. Rates are configurable via env.
Behind a reverse proxy, configure DRF's `NUM_PROXIES` setting so client IPs are identified correctly.

## Logging

One access-log line per request (`METHOD path -> status in ms user=ID`, WARNING for 4xx/5xx) and business-event logs
(registration created/cancelled, event full, schedule conflicts). Every line carries a request id, which is also returned as
`X-Request-ID` (an incoming, well-formed `X-Request-ID` is honoured so traces can span services).

## API versioning

URL-based: everything lives under `/api/v1/`. Breaking changes ship as `/api/v2/` with its own router/serializers, mounted
alongside v1 in `config/urls.py` (`api_v1`, later `api_v2`), so existing clients keep working while they migrate.
Additive changes (new fields/endpoints) stay in v1.

## CI

GitHub Actions (`.github/workflows/ci.yml`): ruff lint → Django check → "no missing migrations" → OpenAPI schema validation
(`--fail-on-warn`) → pytest on a PostgreSQL service with a **90% coverage gate** → Docker image build.

## Database schema

See [`docs/ERD.md`](docs/ERD.md) (Mermaid ER diagram, constraints and indexes).
