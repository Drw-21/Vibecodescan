# Database schema

PostgreSQL 17. The exact definition is in `backend/migrations`. Every business table has
`organization_id`, row-level security, and links that include `organization_id`.

## Foundation
| Table | Holds |
|---|---|
| `users`, `sessions`, `password_resets`, `login_attempts` | People and signing in. Not tied to one business |
| `organizations`, `branches`, `devices` | The business, its shops and tills |
| `roles`, `memberships`, `membership_roles`, `membership_branches`, `invitations` | Who may do what, and where |
| `audit_log` | Who changed what. Can only be added to |
| `idempotency_keys` | Answers to requests that may be repeated |
| `document_sequences` | Receipt, order and entry numbers without gaps or repeats |
| `outbox_events`, `email_messages` | Background work and emails waiting to be sent |
