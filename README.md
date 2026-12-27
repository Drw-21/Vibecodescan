# BusinessOS

Sales, stock and accounts for shops and pharmacies, starting in Uganda. Many businesses can use
one installation, and each one sees only its own data.

What works today, and what does not yet, is listed honestly in
[IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md).

## Try it on your computer

You need [Docker](https://docs.docker.com/get-docker/).

1. Copy `.env.example` to `.env`.
2. Fill in the three secrets. `openssl rand -hex 32` makes a good one.
3. Use the "try it on your own computer" lines in that file.
4. Run `docker compose up --build -d`, then open <http://localhost>.

To put it on the internet, follow [DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md).

## For developers

```sh
# Database and Redis for development and tests (throwaway data)
docker run -d --name bos-pg -p 55432:5432 -e POSTGRES_PASSWORD=postgres postgres:17-alpine
docker run -d --name bos-redis -p 56379:6379 redis:7-alpine

cd backend && uv sync && uv run pytest -n 4
cd frontend && npm ci && npm test && npm run e2e -- --trace off
```

| Folder | Contents |
|---|---|
| `backend/app/core` | Money, IDs, permissions, database access. Knows nothing about the business |
| `backend/app/modules` | One folder per business area: rules, storage and API |
| `backend/migrations` | Every database change, in order |
| `frontend/app`, `frontend/features` | Pages, and the screens they show |
| `infrastructure`, `docker-compose.yml` | Containers, the web proxy and backups |
| `load-tests` | Speed tests and failure drills |
| `docs` | Design, security, testing, deployment and status |
