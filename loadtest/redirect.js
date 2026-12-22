// Redirect load test: constant arrival rate against a pool of pre-created links.
// Run: docker compose run --rm k6 run /scripts/redirect.js   (RATE, DURATION, LINKS env vars)
import http from "k6/http";
import { check } from "k6";

const BASE = __ENV.BASE_URL || "http://localhost:8000";
const RATE = Number(__ENV.RATE || 1000);
const LINKS = Number(__ENV.LINKS || 200);

export const options = {
  discardResponseBodies: true,
  scenarios: {
    redirects: {
      executor: "constant-arrival-rate",
      rate: RATE,
      timeUnit: "1s",
      duration: __ENV.DURATION || "60s",
      preAllocatedVUs: 200,
      maxVUs: 1000,
    },
  },
  thresholds: {
    "http_req_duration{name:redirect}": ["p(99)<15"],
    checks: ["rate>0.999"],
  },
  summaryTrendStats: ["avg", "med", "p(90)", "p(95)", "p(99)", "max"],
};

// Creating links needs a raised rate limit: RATE_LIMIT_REQUESTS=100000 on the api service.
export function setup() {
  const codes = [];
  for (let i = 0; i < LINKS; i++) {
    const res = http.post(
      `${BASE}/api/links`,
      JSON.stringify({ url: `https://example.com/page/${i}` }),
      { headers: { "Content-Type": "application/json" }, responseType: "text" },
    );
    if (res.status !== 201) throw new Error(`create failed: ${res.status} ${res.body}`);
    codes.push(res.json("code"));
  }
  // Warm-up pass so the "cache on" run measures hits, not first-request misses.
  for (const code of codes) http.get(`${BASE}/${code}`, { redirects: 0 });
  return { codes };
}

export default function (data) {
  const code = data.codes[Math.floor(Math.random() * data.codes.length)];
  const res = http.get(`${BASE}/${code}`, { redirects: 0, tags: { name: "redirect" } });
  check(res, { "is 302": (r) => r.status === 302 });
}
