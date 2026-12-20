// k6 load test: Read endpoints (F-PHASE3-05)
// Usage:
//   BASE_URL=http://localhost:8000 ACCESS_TOKEN=... ADMIN_TOKEN=... \
//     k6 run --vus 50 --duration 2m apps/api/tests/load/read_endpoints.js
// ADMIN_TOKEN is optional; admin usage is skipped when absent.

import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter, Rate, Trend } from 'k6/metrics';

const errorRate = new Rate('errors');
const requestDuration = new Trend('request_duration');
const readsTotal = new Counter('reads_total');

export const baseURL = (
  __ENV.BASE_URL || 'http://localhost:8000'
).replace(/\/$/, '') + '/api/v1';

function authHeaders(token) {
  return {
    Authorization: `Bearer ${token}`,
    'Content-Type': 'application/json',
  };
}

function record(res, ok, countRead = true) {
  requestDuration.add(res.timings.duration);
  errorRate.add(!ok);
  if (ok && countRead) readsTotal.add(1);
}

// GET /usage/me
export function getMyUsage() {
  const res = http.get(`${baseURL}/usage/me`, {
    headers: authHeaders(__ENV.ACCESS_TOKEN || 'test-token'),
  });
  const ok = check(res, {
    'usage status is 200': (r) => r.status === 200,
    'usage has totals': (r) => r.status === 200 && r.json('totals') !== undefined,
  });
  record(res, ok);
  sleep(1);
}

// GET /admin/llm/usage
export function getAdminUsage() {
  const res = http.get(`${baseURL}/admin/llm/usage`, {
    headers: authHeaders(__ENV.ADMIN_TOKEN || 'admin-test-token'),
    query: {
      date_from: __ENV.DATE_FROM || '2026-12-01',
      date_to: __ENV.DATE_TO || '2026-12-19',
      group_by: __ENV.GROUP_BY || 'model',
    },
  });
  const ok = check(res, {
    'admin usage status is 200': (r) => r.status === 200,
    'admin usage has totals': (r) => r.status === 200 && r.json('totals') !== undefined,
    'admin usage has daily': (r) => r.status === 200 && Array.isArray(r.json('daily')),
  });
  record(res, ok);
  sleep(1);
}

// GET /matches
export function listMatches() {
  const res = http.get(`${baseURL}/matches`, {
    headers: authHeaders(__ENV.ACCESS_TOKEN || 'test-token'),
    query: { limit: 20, sort: 'score' },
  });
  const ok = check(res, {
    'matches status is 200': (r) => r.status === 200,
    'matches has items': (r) => r.status === 200 && Array.isArray(r.json('items')),
  });
  record(res, ok);
  sleep(1);
}

// GET /batches (returns a bare list)
export function listBatches() {
  const res = http.get(`${baseURL}/batches`, {
    headers: authHeaders(__ENV.ACCESS_TOKEN || 'test-token'),
  });
  const ok = check(res, {
    'batches status is 200': (r) => r.status === 200,
    'batches is a list': (r) => r.status === 200 && Array.isArray(r.json()),
  });
  record(res, ok);
  sleep(1);
}

// GET /portals (returns a bare list)
export function listPortals() {
  const res = http.get(`${baseURL}/portals`, {
    headers: authHeaders(__ENV.ACCESS_TOKEN || 'test-token'),
  });
  const ok = check(res, {
    'portals status is 200': (r) => r.status === 200,
    'portals is a list': (r) => r.status === 200 && Array.isArray(r.json()),
  });
  record(res, ok);
  sleep(1);
}

export const options = {
  thresholds: {
    errors: ['rate<0.05'],
    request_duration: ['p(95)<2000'],
    reads_total: ['rate>10'],
  },
};

export default function () {
  listMatches();
  listBatches();
  listPortals();
  if (__ITER % 5 === 0) getMyUsage();
  if (__ENV.ADMIN_TOKEN && __ITER % 10 === 0) getAdminUsage();
}
