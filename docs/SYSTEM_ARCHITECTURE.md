# System architecture

One application split into modules with checked boundaries, not many small services. It is simpler
to run on one server, and a sale, its stock movement and its accounting entry are saved together or
not at all.

```mermaid
flowchart LR
  B[Browser or installed app] -->|HTTPS| P[Caddy proxy]
  P -->|pages| W[Next.js]
  P -->|/api| A[FastAPI]
  A --> D[(PostgreSQL)]
  A --> R[(Redis)]
  K[Celery worker] --> D
  K --> R
  S[Scheduler] --> R
```

| Part | Job | If it stops |
|---|---|---|
| Caddy | HTTPS and routing. The only public part | Nothing is reachable |
| Next.js | Pages | No new pages open |
| FastAPI | All business rules and permissions | No changes can be saved |
| PostgreSQL | The only source of truth | The API reports it is not ready |
| Redis | Rate limits, and waking the worker | Rate limits pause and background work waits. No data is lost |
| Worker | Emails and follow-up work | Work waits in PostgreSQL and is retried |

## Main decisions

- **Separation between businesses** is enforced twice: every query filters by business, and
  PostgreSQL row-level security refuses other rows even if a query forgets to.
- **One request, one transaction.** The answer is sent only after the data is safely stored.
- **Idempotency keys** make a repeated request return the first answer, so a lost connection cannot
  sell something twice.
- **Background work is stored with the change that caused it** (`outbox_events`).
- **IDs** are UUID version 7: hard to guess, sorted by time, and can be made on an offline till.
- **Selling offline** keeps sales on the device until the server accepts them. See
  [OFFLINE_SELLING.md](OFFLINE_SELLING.md).
- **Times** are stored in UTC and shown in the business's time zone.
