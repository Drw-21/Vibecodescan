// A working day squeezed into a test. 4 in 10 people are cashiers who finish one sale a minute;
// the others look things up, order, receive and read reports. Each makes a request about every
// 5 seconds. Slow-by-nature pages (reports, insights) are measured apart from ordinary ones.
import { check, sleep } from "k6";
import http from "k6/http";
import { Counter } from "k6/metrics";
import { SharedArray } from "k6/data";

// Shared between everyone, as a copy for each of 1,000 people would fill the memory.
const load = (name) => new SharedArray(name, () => JSON.parse(open(__ENV.DATA))[name]);
const data = { shops: load("shops"), users: load("users") };
const API = `${__ENV.URL}/api/v1`;
const VUS = Number(__ENV.VUS || 10);
const saved = new Counter("sales_saved");
const crashed = new Counter("server_errors");

// People arrive over 20 seconds. Sudden arrival is what SPIKE=1 measures.
const steady = {
  scenarios: {
    people: {
      executor: "ramping-vus",
      startVUs: 1,
      stages: [
        { duration: "20s", target: VUS },
        { duration: __ENV.DURATION || "60s", target: VUS },
        { duration: "1s", target: 0 },
      ],
      gracefulRampDown: "40s",
    },
  },
};
// From a quiet shop to ten times as many people at once, and back.
const spike = {
  scenarios: {
    people: {
      executor: "ramping-vus",
      startVUs: Math.ceil(VUS / 10),
      stages: [
        { duration: "20s", target: Math.ceil(VUS / 10) },
        { duration: "3s", target: VUS },
        { duration: "25s", target: VUS },
        { duration: "3s", target: Math.ceil(VUS / 10) },
        { duration: "15s", target: Math.ceil(VUS / 10) },
      ],
    },
  },
};
export const options = {
  ...(__ENV.SPIKE ? spike : steady),
  insecureSkipTLSVerify: true,
  summaryTrendStats: ["avg", "med", "p(95)", "p(99)", "max"],
  thresholds: {
    "http_req_duration{kind:routine}": ["p(95)<500"],
    "http_req_duration{kind:sale}": ["p(95)<1000"],
    "http_req_duration{kind:order}": ["p(95)<1000"],
    "http_req_duration{kind:report}": ["max>=0"],
    "http_req_duration{kind:sign_in}": ["max>=0"],
    http_req_failed: ["rate<0.01"],
  },
};

const pick = (list) => list[Math.floor(Math.random() * list.length)];
const chance = (part) => Math.random() < part;
const pause = () => sleep(2.5 + Math.random() * 5);
const day = (back) => new Date(Date.now() - back * 86400000).toISOString().slice(0, 10);
const key = () => `${__VU}-${__ITER}-${Date.now()}-${Math.random()}`;

export default function () {
  const number = (__VU - 1) % data.users.length;
  const user = data.users[number];
  const shop = data.shops[number % data.shops.length];
  const base = `${API}/organizations/${shop.id}`;
  const headers = {
    Cookie: `businessos_session=${user.session}`,
    "X-CSRF-Token": user.csrf,
    "Content-Type": "application/json",
  };
  const note = (response, kind) => {
    if (response.status >= 500 || response.status === 0) crashed.add(1, { kind });
    return check(response, { answered: (r) => r.status >= 200 && r.status < 300 });
  };
  const get = (path, kind = "routine", name = path.split("?")[0]) =>
    note(http.get(base + path, { headers, tags: { kind, name } }), kind);
  const post = (path, body, kind) => {
    const response = http.post(base + path, JSON.stringify(body), {
      headers: { ...headers, "Idempotency-Key": key() },
      tags: { kind, name: path },
    });
    return note(response, kind) ? response.json() : null;
  };

  sleep(Math.random() * 5); // People do not all start at the same moment.
  if ((number + Math.floor(number / data.shops.length)) % 10 < 4) cashier();
  else office();

  function cashier() {
    const till = shop.tills[Math.floor(number / data.shops.length) % shop.tills.length];
    const basket = [];
    for (let step = 0; step < 11; step++) {
      const [id, price] = pick(shop.items);
      if (step % 4 === 3) get(`/sales?branch_id=${shop.branch}&limit=20`);
      else {
        const search = encodeURIComponent(chance(0.5) ? pick(["Soap", "Rice", "Milk"]) : "");
        get(`/till/items?branch_id=${shop.branch}&search=${search}`);
        if (basket.length < 4 && !basket.some((line) => line.pack_id === id)) {
          basket.push({ pack_id: id, quantity: String(1 + (step % 3)), unit_price: price });
        }
      }
      pause();
    }
    const total = basket.reduce((sum, line) => sum + Number(line.quantity) * Number(line.unit_price), 0);
    const half = Math.floor(total / 2);
    const payments = chance(0.3)
      ? [{ method: "mtn_momo", amount: String(half), reference: "TEST" }, { method: "cash", amount: String(total - half) }]
      : [{ method: "cash", amount: String(total) }];
    if (post("/sales", { shift_id: till, lines: basket, payments }, "sale")) saved.add(1);
    pause();
  }

  function office() {
    const branch = `branch_id=${shop.branch}`;
    const what = Math.random();
    if (what < 0.3) get(`/stock?${branch}&search=${pick(["Soap", "Tea", "Oil"])}`);
    else if (what < 0.5) get(`/products?search=${pick(["Soap", "Tea", "Oil"])}`);
    else if (what < 0.65) get(`/sales?${branch}`);
    else if (what < 0.75) get(`/stock/movements?${branch}`);
    else if (what < 0.82) get(`/customers`);
    else if (what < 0.88) get(`/reports/dashboard?since=${day(0)}&until=${day(0)}`, "report");
    else if (what < 0.9) get(`/reports/profit-and-loss?since=${day(30)}&until=${day(0)}`, "report");
    else if (what < 0.92) get(`/insights/products?since=${day(30)}&until=${day(0)}`, "report");
    else if (what < 0.93) get(`/insights/stock?${branch}`, "report");
    else if (what < 0.99) order();
    else {
      const body = JSON.stringify({ email: shop.email, password: "Correct-horse-9-battery" });
      const options = { headers: { "Content-Type": "application/json" }, tags: { kind: "sign_in", name: "/auth/login" } };
      note(http.post(`${API}/auth/login`, body, options), "sign_in");
      http.cookieJar().clear(API);
    }
    pause();
  }

  function order() {
    const [pack_id, price] = pick(shop.items);
    const common = { supplier_id: shop.supplier, branch_id: shop.branch };
    const line = { pack_id, quantity: "5", unit_cost: String(Math.floor(Number(price) * 0.6)) };
    const made = post("/purchase-orders", { ...common, lines: [line] }, "order");
    if (!made) return;
    pause();
    const placed = post(`/purchase-orders/${made.id}/place`, {}, "order");
    if (!placed) return;
    pause();
    const lines = [{ pack_id, quantity: "5", order_line_id: made.lines[0].id }];
    post("/goods-receipts", { ...common, order_id: made.id, lines }, "order");
  }
}

export function handleSummary(result) {
  const m = result.metrics;
  const time = (kind) => {
    const v = m[`http_req_duration{kind:${kind}}`]?.values;
    return v ? `${Math.round(v.med)} / ${Math.round(v["p(95)"])} / ${Math.round(v["p(99)"])}` : "-";
  };
  const value = (name, field) => m[name]?.values[field] ?? 0;
  const row = {
    people: VUS,
    "requests/s": value("http_reqs", "rate").toFixed(1),
    "routine med/p95/p99 ms": time("routine"),
    "sale med/p95/p99 ms": time("sale"),
    "order med/p95/p99 ms": time("order"),
    "report med/p95/p99 ms": time("report"),
    "sign-in med/p95/p99 ms": time("sign_in"),
    "failed %": (100 * value("http_req_failed", "rate")).toFixed(2),
    "server errors": value("server_errors", "count"),
    "sales saved": value("sales_saved", "count"),
  };
  return { stdout: JSON.stringify(row) + "\n" };
}
