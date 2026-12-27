# Load tests

For a throwaway copy of the system only. They fill it with invented businesses.

| File | Does |
|---|---|
| `compose.yml` | Opens the database to this computer and lifts the sign-in limit, for the test only |
| `prepare.py` | Makes 50 businesses, 1,000 signed-in people and 200,000 past sales |
| `mix.js` | k6: cashiers selling and office staff looking things up, ordering and receiving |
| `drills.py` | Stops or kills one part after another while tills are selling |
| `check.py` | Afterwards: every sale is there once and all books agree |

```sh
# In .env: SITE_ADDRESS=localhost, BUSINESSOS_PUBLIC_APP_URL=https://localhost
COMPOSE="docker compose -p loadtest -f $PWD/docker-compose.yml -f $PWD/load-tests/compose.yml"
DB=postgresql://businessos_owner:PASSWORD@localhost:55433/businessos
$COMPOSE up --build -d --wait
cd backend
uv run python ../load-tests/prepare.py https://localhost $DB /tmp/load.json
docker run --rm -i --network host -v /tmp/load.json:/load.json:ro -v $PWD/../load-tests:/t:ro grafana/k6 \
  run -q -e DATA=/load.json -e URL=https://localhost -e VUS=100 -e DURATION=60s /t/mix.js   # SPIKE=1 for a rush
uv run python ../load-tests/drills.py https://localhost $DB /tmp/load.json "$COMPOSE"
uv run python ../load-tests/check.py $DB
$COMPOSE down -v   # Deletes the invented data.
```
