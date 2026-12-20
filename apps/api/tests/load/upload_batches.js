// k6 load test: Resume upload + batch creation (F-PHASE3-05)
// Usage:
//   BASE_URL=http://localhost:8000 ACCESS_TOKEN=... RESUME_ID=<uuid> \
//     k6 run --vus 15 --duration 2m apps/api/tests/load/upload_batches.js
// RESUME_ID enables the batch-creation leg; uploads always run.

import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter, Rate, Trend } from 'k6/metrics';

const errorRate = new Rate('errors');
const requestDuration = new Trend('request_duration');
const uploadsTotal = new Counter('uploads_total');

export const baseURL = (
  __ENV.BASE_URL || 'http://localhost:8000'
).replace(/\/$/, '') + '/api/v1';

function authHeaders(token, json = false) {
  const headers = { Authorization: `Bearer ${token}` };
  if (json) headers['Content-Type'] = 'application/json';
  return headers;
}

function record(res, ok) {
  requestDuration.add(res.timings.duration);
  errorRate.add(!ok);
}

const RESUME_TEXT = `Senior Software Engineer
senior-engineer@example.com
+1-555-0123

John Doe
123 Tech Street
San Francisco, CA 94105

PROFESSIONAL EXPERIENCE
Senior Software Engineer, TechCorp (2021-present)
- Built APIs with FastAPI and PostgreSQL
- Designed scalable microservices architecture
- Mentored junior developers

Software Engineer, StartupXYZ (2019-2021)
- Developed RESTful APIs
- Worked with Redis for caching
- Deployed on Docker and Kubernetes

EDUCATION
MS in Computer Science, University of California (2017)
BS in Mathematics, State University (2015)

SKILLS
Python, FastAPI, PostgreSQL, Redis, Docker, Kubernetes, AWS, GCP, Linux, Git
`;

// POST /resumes (multipart upload; k6 builds the boundary automatically).
export function uploadResume() {
  const body = {
    file: http.file(RESUME_TEXT, 'load-test-resume.txt', 'text/plain'),
    title: `load-test-${__VU}-${__ITER}`,
  };
  const res = http.post(`${baseURL}/resumes`, body, {
    headers: authHeaders(__ENV.ACCESS_TOKEN || 'test-token'),
  });
  const ok = check(res, {
    'upload status is 202': (r) => r.status === 202,
    'upload has resume_id': (r) => r.status === 202 && !!r.json('resume_id'),
    'upload has task_id': (r) => r.status === 202 && !!r.json('task_id'),
  });
  record(res, ok);
  if (ok) uploadsTotal.add(1);
  sleep(1);
}

// GET /resumes (returns a bare list).
export function listResumes() {
  const res = http.get(`${baseURL}/resumes`, {
    headers: authHeaders(__ENV.ACCESS_TOKEN || 'test-token'),
  });
  const ok = check(res, {
    'resumes status is 200': (r) => r.status === 200,
    'resumes is a list': (r) => r.status === 200 && Array.isArray(r.json()),
  });
  record(res, ok);
  sleep(1);
}

// POST /batches using an existing resume UUID.
export function createBatchFromResume() {
  if (!__ENV.RESUME_ID) return;
  const payload = {
    resume_id: __ENV.RESUME_ID,
    selection: { mode: 'all' },
    options: { style: 'classic', cover_letter: false, limit: 10 },
  };
  const res = http.post(`${baseURL}/batches`, JSON.stringify(payload), {
    headers: authHeaders(__ENV.ACCESS_TOKEN || 'test-token', true),
  });
  const ok = check(res, {
    'batch status is 201': (r) => r.status === 201,
    'batch has id': (r) => r.status === 201 && !!r.json('id'),
  });
  record(res, ok);
  sleep(1);
}

export const options = {
  thresholds: {
    errors: ['rate<0.05'],
    request_duration: ['p(95)<3000'],
    uploads_total: ['rate>0.5'],
  },
};

export default function () {
  uploadResume();
  listResumes();
  createBatchFromResume();
}
