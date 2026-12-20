// k6 load test: Batch fan-out (F-PHASE3-05)
// Usage:
//   BASE_URL=http://localhost:8000 ACCESS_TOKEN=... \
//     RESUME_ID=<uuid> JOB_IDS=<uuid,uuid,...> BATCH_ID=<uuid> \
//     k6 run --vus 20 --duration 3m apps/api/tests/load/batch_fan_out.js
// RESUME_ID/JOB_IDS enable batch creation; BATCH_ID enables stream checks.

import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter, Rate, Trend } from 'k6/metrics';

const errorRate = new Rate('errors');
const requestDuration = new Trend('request_duration');
const batchesTotal = new Counter('batches_total');

export const baseURL = (
  __ENV.BASE_URL || 'http://localhost:8000'
).replace(/\/$/, '') + '/api/v1';

const canCreateBatch = Boolean(__ENV.RESUME_ID && __ENV.JOB_IDS);

function authHeaders(token) {
  return {
    Authorization: `Bearer ${token}`,
    'Content-Type': 'application/json',
  };
}

function record(res, ok) {
  requestDuration.add(res.timings.duration);
  errorRate.add(!ok);
}

// POST /batches with a caller-supplied set of real job UUIDs.
export function createBatchBulk() {
  const jobIds = (__ENV.JOB_IDS || '').split(',').map((id) => id.trim()).filter(Boolean);
  if (!__ENV.RESUME_ID || jobIds.length === 0) return;

  const payload = {
    resume_id: __ENV.RESUME_ID,
    selection: { mode: 'selected', job_ids: jobIds },
    options: {
      style: 'classic',
      cover_letter: false,
      limit: jobIds.length,
      max_cost_usd: 100.0,
    },
  };
  const res = http.post(`${baseURL}/batches`, JSON.stringify(payload), {
    headers: authHeaders(__ENV.ACCESS_TOKEN || 'test-token'),
  });
  const ok = check(res, {
    'batch status is 201': (r) => r.status === 201,
    'batch has id': (r) => r.status === 201 && r.json('id') !== undefined,
    'batch has queued items': (r) => r.status === 201 && (r.json('queued') || 0) > 0,
  });
  record(res, ok);
  if (ok) batchesTotal.add(1);
  sleep(1);
}

// GET /batches/{batch_id}/stream (SSE; bounded so k6 does not wait forever).
export function streamBatch(batchId) {
  const res = http.get(`${baseURL}/batches/${batchId}/stream`, {
    headers: authHeaders(__ENV.ACCESS_TOKEN || 'test-token'),
    timeout: '5s',
  });
  const ok = check(res, {
    'stream status is 200': (r) => r.status === 200,
  });
  record(res, ok);
  sleep(1);
}

// GET /batches (returns a bare list).
export function listBatchesWithFilter() {
  const res = http.get(`${baseURL}/batches`, {
    headers: authHeaders(__ENV.ACCESS_TOKEN || 'test-token'),
    query: { limit: 50, status: 'running' },
  });
  const ok = check(res, {
    'batches status is 200': (r) => r.status === 200,
    'batches is a list': (r) => r.status === 200 && Array.isArray(r.json()),
  });
  record(res, ok);
  sleep(1);
}

const throughputThreshold = canCreateBatch ? { batches_total: ['rate>1'] } : {};

export const options = {
  thresholds: {
    errors: ['rate<0.05'],
    request_duration: ['p(95)<3000'],
    ...throughputThreshold,
  },
};

export default function () {
  listBatchesWithFilter();
  if (__ENV.BATCH_ID) streamBatch(__ENV.BATCH_ID);
  createBatchBulk();
}
