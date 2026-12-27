# Security

| Risk | Protection | Checked by |
|---|---|---|
| One business seeing another's data | Permission check, query filter, and row-level security with a restricted database account | `test_database_security.py`, over every table and endpoint |
| Stolen password | Argon2 hashing, limits on failed attempts, optional two-step sign-in | `test_authentication.py` |
| Stolen session | Random token in an `HttpOnly`, `Secure`, `SameSite=Lax` cookie; only its hash is stored | `test_authentication.py` |
| Another site acting as the user (CSRF) | A token tied to the session, required for every change | `test_changes_need_the_csrf_token` |
| Injected scripts (XSS) | React escaping and a strict content policy with a new nonce per page | Browser tests fail on policy errors |
| Staff giving themselves power | Nobody can grant a permission they do not hold | `test_staff_managers_cannot_give_themselves_more_power` |
| Hidden changes | Audit log that even the database owner cannot edit without removing its trigger | `test_the_audit_log_cannot_be_changed...` |
| Floods of requests | Limits per session and address, and on request size | `test_platform.py` |
| Leaked secrets | Read from the environment only; production refuses to start with the development secret | `test_production_refuses_unsafe_settings` |
| The AI analyst changing or leaking something | It has only read lookups, each in a read-only database transaction with the asker's own permissions. Off until the owner agrees. Names of customers, patients and staff in the records are not sent | `test_analyst.py` |
| The AI analyst inventing figures | Every number in an answer must appear in a lookup, or the answer is not shown | `test_invented_figures_are_never_shown` |
| A till inventing sales while offline | The server checks the seller, till, number and total again; only managers can send another person's sales; differences are listed | `test_offline.py` |

## Review against the OWASP Top 10:2025
Reviewed by the developer (an AI), which is not an independent check. "Tested" means against the running
system in production mode over HTTPS, on 27 December 2026.

| Risk | What was looked at | Result |
|---|---|---|
| A01 Access control | Automatic tests over every endpoint and table; people of other businesses and branches | No way in found |
| A02 Misconfiguration | Tested from outside: API description, measurements, health and hidden files are not reachable; strict headers; only Caddy is public; containers run without extra rights | Fixed: the browser is now told to use only HTTPS, and slow visitors are disconnected |
| A03 Supply chain | `pip-audit` and `npm audit` on all pinned versions | No known weaknesses. Now checked on every push |
| A04 Cryptography | HTTPS, Argon2 passwords, hashed session tokens, encrypted two-step secrets and backups | Fine. The database disk itself is not encrypted; use a server that offers it |
| A05 Injection | `bandit`; no query is built from people's text; React escapes text; exported spreadsheets cannot run formulas | None found |
| A06 Design | One key for each sale, approvals, limits, corrections instead of edits | Failure drills lost no sale |
| A07 Sign-in | Tested: secure cookie; a made-up sender address does not get around the limits; changing a password ends other sessions | Fine. Two-step sign-in is offered, not forced |
| A08 Integrity | Locked versions, records that cannot be edited, backups that are read back | Fixed: a backup could be spoiled by the backup check itself |
| A09 Logging and alerts | Audit log, one request ID from screen to log, slow queries, limited log size | **Gap:** nothing sends alerts by itself |
| A10 Exceptional conditions | Each part was stopped or killed during sales | Fixed: a rush of people could jam the API for minutes. It now queues, then says it is busy |

## Known limits
- Prices, items and waiting sales on a till are not encrypted there. Use a screen lock.
- If Redis stops, request limits are not applied, so that shops can keep selling. The limit on failed
  sign-ins is kept in PostgreSQL and still applies.
- The figure check proves that a number exists in the records, not that the sentence around it is right.
  The figures behind each answer are shown so that people can check.
- Whatever a person types into the analyst is sent to the outside service, names included.
- When registering, a person can find out whether an email address already has an account.
- No outside penetration test has been done. Arrange one before storing real customers' data.
- Uganda's Data Protection and Privacy Act, 2019 applies to customer and prescription records. Ask a
  lawyer about registration and retention.

Report a security problem privately to the owner, not in a public issue.
