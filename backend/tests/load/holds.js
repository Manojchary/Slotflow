// 100 customers ask for the same slot at the same moment, over real HTTP, for several slots.
import http from 'k6/http'
import { sleep } from 'k6'
import { Counter } from 'k6/metrics'

const seed = JSON.parse(open('/data/seed.json'))
const rounds = seed.slots_to_hold.length
const won = new Counter('won')
const refused = new Counter('refused')
const other = new Counter('other')

export const options = {
  scenarios: {
    holds: { executor: 'per-vu-iterations', vus: seed.tokens.length, iterations: rounds },
  },
  thresholds: Object.fromEntries(
    seed.slots_to_hold.flatMap((_, round) => [
      [`won{round:${round}}`, ['count==1']],
      [`refused{round:${round}}`, [`count==${seed.tokens.length - 1}`]],
    ]),
  ),
  summaryTrendStats: ['med', 'p(95)', 'p(99)', 'max'],
}

export function setup() {
  return { start: Date.now() + 2000 }
}

export default function ({ start }) {
  // Everyone waits for the same moment.
  sleep(Math.max(0, start + __ITER * 5000 - Date.now()) / 1000)
  const response = http.post(
    'http://api:8000/api/v1/bookings/holds',
    JSON.stringify({ slot_id: seed.slots_to_hold[__ITER] }),
    {
      headers: {
        'Content-Type': 'application/json',
        'X-SlotFlow-Request': '1',
        'Idempotency-Key': `load-${__VU}-${__ITER}`,
        Cookie: `slotflow_access=${seed.tokens[__VU - 1]}`,
      },
    },
  )
  const counter = { 201: won, 409: refused }[response.status] || other
  counter.add(1, { round: String(__ITER) })
}

export function handleSummary({ metrics }) {
  const count = (name) => (metrics[name] ? metrics[name].values.count : 0)
  const time = metrics.http_req_duration.values
  const result = {
    slots: rounds,
    customers_per_slot: seed.tokens.length,
    held: count('won'),
    refused: count('refused'),
    other_answers: count('other'),
    p50_ms: Number(time.med.toFixed(1)),
    p95_ms: Number(time['p(95)'].toFixed(1)),
    max_ms: Number(time.max.toFixed(1)),
  }
  return { stdout: `${JSON.stringify(result)}\n` }
}
