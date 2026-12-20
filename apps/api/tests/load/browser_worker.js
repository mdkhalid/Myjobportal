// k6 load test: Browser-worker throughput (F-PHASE3-05)
// Usage:
//   BASE_URL=http://localhost:8000 ACCESS_TOKEN=... ADMIN_TOKEN=... \
//     BATCH_ID=<uuid> ITEM_ID=<uuid> TASK_ID=<uuid> \
//     k6 run --vus 10 --duration 2m apps/api/tests/load/browser_worker.js
// Apply attempts use dry_run=true so no real portal submission is made.
// BATCH_ID/ITEM_ID enable submit checks; TASK_ID and ADMIN_TOKEN enable the
// status/admin listing checks.

import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter, Rate, Trend } from 'k6/metrics';

const errorRate = new Rate('errors');
const requestDuration = new Trend('request_duration');
const attemptsTotal = new Counter('attempts_total');

export const baseURL = (
  __ENV.BASE_URL || 'http://localhost:8000'
).replace(/\/$/, '') + '/api/v1';

const canSubmit = Boolean(__ENV.BATCH_ID && __ENV.ITEM_ID);

function authHeaders(token, json = false) {
  const headers = { Authorization: `Bearer ${token}` };
  if (json) headers['Content-Type'] = 'application/json';
  return headers;
}

function record(res, ok) {
  requestDuration.add(res.timings.duration);
  errorRate.add(!ok);
}

// POST /agent/apply/attempts (dry run — validates browser-worker intake).
export function submitApplyAttempt() {
  if (!canSubmit) return;
  const payload = {
    batch_id: __ENV.BATCH_ID,
    item_id: __ENV.ITEM_ID,
    dry_run: true,
  };
  const res = http.post(`${baseURL}/agent/apply/attempts`, JSON.stringify(payload), {
    headers: authHeaders(__ENV.ACCESS_TOKEN || 'test-token', true),
  });
  const ok = check(res, {
    'attempt status is 201': (r) => r.status === 201,
    'attempt has id': (r) => r.status === 201 && !!r.json('id'),
  });
  record(res, ok);
  if (ok) attemptsTotal.add(1);
  sleep(1);
}

// GET /tasks/{task_id}
export function checkTaskStatus(taskId) {
  if (!taskId) return;
  const res = http.get(`${baseURL}/tasks/${taskId}`, {
    headers: authHeaders(__ENV.ACCESS_TOKEN || 'test-token'),
  });
  const ok = check(res, {
    'task status is 200': (r) => r.status === 200,
    'task has status': (r) => r.status === 200 && !!r.json('status'),
  });
  record(res, ok);
  sleep(1);
}

// GET /admin/tasks (returns a bare list).
export function listAdminTasks() {
  if (!__ENV.ADMIN_TOKEN) return;
  const res = http.get(`${baseURL}/admin/tasks`, {
    headers: authHeaders(__ENV.ADMIN_TOKEN),
    query: { status: 'running', limit: 50 },
  });
  const ok = check(res, {
    'admin tasks status is 200': (r) => r.status === 200,
    'admin tasks is a list': (r) => r.status === 200 && Array.isArray(r.json()),
  });
  record(res, ok);
  sleep(1);
}

const throughputThreshold = canSubmit ? { attempts_total: ['rate>0.5'] } : {};

export const options = {
  thresholds: {
    errors: ['rate<0.05'],
    request_duration: ['p(95)<2500'],
    ...throughputThreshold,
  },
};

export default function () {
  submitApplyAttempt();
  checkTaskStatus(__ENV.TASK_ID);
  listAdminTasks();
}
