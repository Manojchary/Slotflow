// Reads the free times of random resources and days, like the page a customer books from.
// SHAPE=steady sends a fixed number of requests per second, so response times can be compared.
// SHAPE=full has users who never pause, so it shows the highest throughput.
import http from 'k6/http'
import { check } from 'k6'

const seed = JSON.parse(open('/data/seed.json'))
const duration = __ENV.DURATION || '40s'
const scenarios = {
  steady: {
    executor: 'constant-arrival-rate',
    rate: Number(__ENV.RATE || 100),
    timeUnit: '1s',
    duration,
    preAllocatedVUs: 50,
    maxVUs: 200,
  },
  full: { executor: 'constant-vus', vus: Number(__ENV.USERS || 50), duration },
}

export const options = {
  scenarios: { [__ENV.SHAPE]: scenarios[__ENV.SHAPE] },
  thresholds: { http_req_failed: ['rate<0.01'], checks: ['rate>0.99'] },
  summaryTrendStats: ['med', 'p(95)', 'p(99)', 'max'],
}

const pick = (items) => items[Math.floor(Math.random() * items.length)]

export default function () {
  const response = http.get(
    `http://api:8000/api/v1/resources/${pick(seed.resources)}/availability?date_from=${pick(seed.dates)}`,
    { tags: { name: 'availability' } },
  )
  check(response, { 'has free times': (r) => r.status === 200 && r.json('slots').length > 0 })
}

export function handleSummary({ metrics }) {
  const time = metrics.http_req_duration.values
  const result = {
    requests: metrics.http_reqs.values.count,
    per_second: Number(metrics.http_reqs.values.rate.toFixed(1)),
    p50_ms: Number(time.med.toFixed(1)),
    p95_ms: Number(time['p(95)'].toFixed(1)),
    p99_ms: Number(time['p(99)'].toFixed(1)),
    max_ms: Number(time.max.toFixed(1)),
    error_rate: metrics.http_req_failed.values.rate,
    // Requests that k6 could not send in time, because the API was too slow.
    dropped: metrics.dropped_iterations ? metrics.dropped_iterations.values.count : 0,
  }
  return { stdout: `${JSON.stringify(result)}\n` }
}
