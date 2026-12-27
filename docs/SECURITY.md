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

## Known limits
- Prices, items and waiting sales on a till are not encrypted there. Use a screen lock.
- If Redis stops, request limits are not applied, so that shops can keep selling. The limit on failed
  sign-ins is kept in PostgreSQL and still applies.
- The figure check proves that a number exists in the records, not that the sentence around it is right.
  The figures behind each answer are shown so that people can check.
- Whatever a person types into the analyst is sent to the outside service, names included.
- No outside penetration test has been done. Arrange one before storing real customers' data.
- Uganda's Data Protection and Privacy Act, 2019 applies to customer and prescription records. Ask a
  lawyer about registration and retention.

Report a security problem privately to the owner, not in a public issue.
