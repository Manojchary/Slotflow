import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'

import { api } from '../api/client'
import type { OpeningPeriod, OwnerResourceDetail } from '../api/types'
import { Submit } from '../components/forms'

const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

interface Row extends OpeningPeriod {
  key: string
}

function toRow(period: OpeningPeriod): Row {
  return {
    key: crypto.randomUUID(),
    weekday: period.weekday,
    // The API answers with seconds, which the time fields do not use.
    opens_at: period.opens_at.slice(0, 5),
    closes_at: period.closes_at.slice(0, 5),
  }
}

export function OpeningHoursForm({ resource }: { resource: OwnerResourceDetail }) {
  const queryClient = useQueryClient()
  const [rows, setRows] = useState(() => resource.opening_hours.map(toRow))
  const save = useMutation({
    mutationFn: (periods: OpeningPeriod[]) =>
      api.put<OwnerResourceDetail>(`/owner/resources/${resource.id}/opening-hours`, { periods }),
    onSuccess: () => queryClient.invalidateQueries(),
  })

  function change(next: Row[]) {
    // "Saved." must disappear as soon as there is something new to save.
    save.reset()
    setRows(next)
  }

  function edit(key: string, changes: Partial<OpeningPeriod>) {
    change(rows.map((row) => (row.key === key ? { ...row, ...changes } : row)))
  }

  function copyMonday() {
    const monday = rows.filter((row) => row.weekday === 0)
    change(WEEKDAYS.flatMap((_, weekday) => monday.map((row) => toRow({ ...row, weekday }))))
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    save.mutate(
      rows.map(({ weekday, opens_at, closes_at }) => ({ weekday, opens_at, closes_at })),
    )
  }

  return (
    <form className="card" onSubmit={submit}>
      <p>
        Times are in {resource.venue.timezone}. To stay open until the end of the day, close at
        12:00 AM (00:00).
      </p>
      {WEEKDAYS.map((name, weekday) => {
        const periods = rows.filter((row) => row.weekday === weekday)
        return (
          <fieldset key={name} className="weekday">
            <legend>{name}</legend>
            {periods.length === 0 && <p>Closed</p>}
            {periods.map((row) => (
              <div key={row.key} className="period">
                <label>
                  Opens
                  <input
                    type="time"
                    required
                    value={row.opens_at}
                    onChange={(event) => edit(row.key, { opens_at: event.target.value })}
                  />
                </label>
                <label>
                  Closes
                  <input
                    type="time"
                    required
                    value={row.closes_at}
                    onChange={(event) => edit(row.key, { closes_at: event.target.value })}
                  />
                </label>
                <button
                  type="button"
                  className="secondary"
                  aria-label={`Remove ${name} hours`}
                  onClick={() => change(rows.filter((other) => other.key !== row.key))}
                >
                  Remove
                </button>
              </div>
            ))}
            <button
              type="button"
              className="secondary"
              aria-label={`Add ${name} hours`}
              onClick={() =>
                change([...rows, toRow({ weekday, opens_at: '09:00', closes_at: '17:00' })])
              }
            >
              Add hours
            </button>
          </fieldset>
        )
      })}
      <button type="button" className="secondary" onClick={copyMonday}>
        Copy Monday to every day
      </button>
      <Submit mutation={save} done="Saved. Customers now see the new times.">
        Save opening hours
      </Submit>
    </form>
  )
}
