# API

The full description is [openapi.json](api/openapi.json), made from the code. In development it can
be browsed at `/api/docs`.

- **Address:** `/api/v1`. Business data is under `/api/v1/organizations/{organization_id}`.
- **Signing in:** `POST /auth/login` sets a cookie and returns `csrf_token`. Send it as
  `X-CSRF-Token` with every change.
- **Repeating safely:** creating requests accept `Idempotency-Key`. The same key and content returns
  the first answer. The same key with other content is refused.
- **Offline sales** go to `POST /sync/sales`, one at a time, with the key the till made for the sale.
  There, the same key always returns the first sale, even with other content.
- **Money and quantities** are text, such as `"1500.50"`. Numbers with a decimal point are refused.
- **Long lists** return `items` and `next_cursor`. Pass it back as `cursor` for the next page.
- **Errors** follow RFC 9457, with a readable `title`, a stable `code`, `details` for each wrong
  field, and a `request_id` for support.

| Status | Meaning |
|---|---|
| 401 | Not signed in |
| 403 | Signed in, but not allowed |
| 404 | Does not exist, or belongs to another business |
| 409 | Conflicts with current data, such as too little stock |
| 422 | Something in the request is wrong |
| 429 | Too many requests |
