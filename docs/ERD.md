# Database schema

```mermaid
erDiagram
    USER ||--o{ EVENT : "organizes"
    USER ||--o{ REGISTRATION : "registers"
    EVENT ||--o{ TRACK : "has"
    EVENT ||--o{ SESSION : "schedules"
    EVENT ||--o{ REGISTRATION : "receives"
    TRACK ||--o{ SESSION : "groups"
    SESSION }o--o{ SPEAKER : "presented by"

    USER {
        bigint id PK
        string username UK
        string email UK
        string role "attendee | organizer"
        bool is_staff
    }
    EVENT {
        bigint id PK
        string title
        text description
        string venue_name
        string venue_address
        string city
        decimal latitude "nullable, set with longitude"
        decimal longitude "nullable, CHECK range"
        int capacity "CHECK > 0"
        timestamptz start_time "IDX"
        timestamptz end_time "CHECK > start_time"
        string status "draft | published | cancelled"
        bigint organizer_id FK
    }
    TRACK {
        bigint id PK
        bigint event_id FK
        string name "UNIQUE (event_id, name)"
        text description
        string room
    }
    SPEAKER {
        bigint id PK
        string name
        string email UK
        text bio
        string company
    }
    SESSION {
        bigint id PK
        bigint event_id FK
        bigint track_id FK "IDX (track_id, start_time)"
        string title
        text description
        timestamptz start_time
        timestamptz end_time "CHECK > start_time"
    }
    REGISTRATION {
        bigint id PK
        bigint event_id FK
        bigint user_id FK "UNIQUE (event_id, user_id)"
        string status "confirmed | cancelled"
        timestamptz registered_at
        timestamptz cancelled_at
    }
```

## Constraints worth knowing

| Table | Constraint | Purpose |
|---|---|---|
| `events_event` | `CHECK (end_time > start_time)` | Valid date range |
| `events_event` | `CHECK (capacity > 0)` | No zero/negative capacity |
| `events_track` | `UNIQUE (event_id, name)` | One track name per event |
| `events_session` | `CHECK (end_time > start_time)` | Valid date range |
| `events_session` | `EXCLUDE USING gist (tstzrange(start_time, end_time, '[)') WITH &&, track_id WITH =)` | **No overlapping sessions in the same track**, enforced by PostgreSQL itself (needs `btree_gist`). `[)` bounds mean back-to-back sessions are allowed. |
| `registrations_registration` | `UNIQUE (event_id, user_id)` | **No duplicate registrations**; re-registering after a cancel reuses the row |

## Indexes

- `events_event (start_time)` and `(status, start_time)`: the default listing/filtering path
- `events_session (track_id, start_time)`: conflict lookups and per-track schedules
- `registrations_registration (event_id, status)`: seat counting
