# Performance report

Measured on 27 December 2026. These are results, not promises: a real server will differ.

**Setup:** one virtual machine with 4 processors (Intel Xeon 2.3 GHz) and 16 GB memory. It ran the whole
system from `docker-compose.yml` in production mode over HTTPS, with 4 API processes. **The test tool
ran on the same machine**, so it took part of the power, and no real network was involved.

**Data:** 50 invented businesses, 200 products each, and over 200,000 past sales (about 1 GB).

**What people did:** 4 in 10 were cashiers who finished one sale a minute. The others searched,
ordered, received goods and read reports. Each made about one request every 5 to 8 seconds.

## Results
95% of requests were answered within this time, in milliseconds:

| People at once | Requests a second | Routine (target 500) | Sale (target 1,000) | Orders and deliveries | Reports | Failed |
|---|---|---|---|---|---|---|
| 10 | 1 | 27 | 53 | 46 | 76 | 0% |
| 50 | 6 | 26 | 64 | 46 | 94 | 0% |
| 100 | 13 | 27 | 55 | 47 | 87 | 0% |
| 250 | 31 | 29 | 76 | 49 | 86 | 0% |
| 500 | 62 | 49 | 124 | 81 | 170 | 0% |
| **1,000** | 110 | **1,758** | **1,428** | 2,030 | 2,188 | 0% |
| Rush from 100 to 1,000 in 3 seconds | 79 | 744 | 74 | 813 | 1,086 | 0% |
| 300 for 12 minutes | 46 | 26 | 55 | 45 | 82 | 0% |

- **Up to 500 people, every target was met.**
- **At 1,000 people nothing failed, but it was slower than the targets.** An earlier run at 1,000 had
  95% of sales within 224 ms, so results near the limit vary. The processors were fully used; the next
  step would be a bigger server, or the database on its own machine.
- Memory of the API stayed the same during the 12 minutes (536 MB, then 541 MB). Longer runs, such
  as a full day, were not done.
- Levels were held for one minute each, so few sales were measured at the small levels.

## Were sales lost or doubled?
No. After all tests, 8,519 sales had been made through the API. Each was there once, with exactly one
accounting entry and payments equal to its total. The stock and accounts of all 50 businesses agreed.

## What the test found
| Problem | Before | After |
|---|---|---|
| At 1,000 people the API jammed while its processors were nearly idle: requests waiting for a database connection held the threads that others needed to finish | 93% failed | 0% failed |

`test_a_rush_does_not_jam_the_server` keeps the first problem from coming back. Failure drills are in
the [deployment guide](DEPLOYMENT_GUIDE.md). To repeat all this, see `load-tests/README.md`.

## Not measured
Forecasting (it runs at night in the background), the AI analyst, the web pages' speed on slow phones,
and offline sales sent by many tills at once.
