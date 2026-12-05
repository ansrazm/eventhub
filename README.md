# EventHub API

Django 5 + DRF + PostgreSQL + JWT backend for managing technical events, tracks, sessions and attendee registrations.

> Status: **Part 1 (foundation)** — project setup, Docker, JWT auth, data model + migrations.
> Part 2 adds CRUD endpoints, conflict validation and registration logic; Part 3 adds tests, docs, throttling and CI.

## Quick start (Docker)
```bash
cp .env.example .env
docker compose up --build
```
- API root: http://localhost:8000/api/v1/
- Swagger: http://localhost:8000/api/docs/
- Health: http://localhost:8000/health/

Create an admin: `docker compose exec web python manage.py createsuperuser`

## Local (without Docker)
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # set DATABASE_URL host to localhost
python manage.py migrate
python manage.py runserver
```

## Auth endpoints (`/api/v1/auth/`)
| Method | Path | Description |
|---|---|---|
| POST | `register/` | Create attendee account |
| POST | `token/` | Obtain access + refresh JWT |
| POST | `token/refresh/` | Refresh access token |
| GET | `me/` | Current user |

## Data model
- **User** (custom): `role` = attendee | organizer
- **Event**: venue, capacity, start/end, status. CHECK `end > start`, `capacity > 0`
- **Track**: belongs to Event; unique `(event, name)`
- **Speaker** ↔ **Session** (M2M)
- **Session**: belongs to Event + Track. CHECK `end > start`; PostgreSQL `ExclusionConstraint` prevents overlapping sessions in the same track (back-to-back allowed, `[)` bounds). Requires the `btree_gist` extension (created by migration).
- **Registration**: unique `(event, user)` prevents duplicates; status confirmed | cancelled

## Decisions / assumptions
- Self-registration always creates an `attendee`; organizers are promoted by an admin (prevents privilege escalation).
- Conflict prevention is enforced at both API-validation level and database level.
- Capacity will be enforced with `select_for_update()` inside a transaction (Part 2).
- API is versioned under `/api/v1/`.
