import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'

import { api } from '../api/client'
import type { Availability, ResourceWithVenue } from '../api/types'
import { QueryState } from '../components/QueryState'
import { addDays, formatDate, formatPrice, formatTime, todayIn } from '../format'

const BOOKING_WINDOW_DAYS = 30
const REFRESH_MS = 30_000

export function ResourcePage() {
  const { resourceId = '' } = useParams()
  const resource = useQuery({
    queryKey: ['resource', resourceId],
    queryFn: () => api.get<ResourceWithVenue>(`/resources/${encodeURIComponent(resourceId)}`),
  })
  return (
    <QueryState query={resource}>
      {(data) => (
        <>
          <title>{`${data.name} · SlotFlow`}</title>
          <p>
            <Link to={`/venues/${data.venue.id}`}>{data.venue.name}</Link>
          </p>
          <h1>{data.name}</h1>
          <p>
            {formatPrice(data.price_paise)} for {data.duration_minutes} minutes. Capacity:{' '}
            {data.capacity}.
          </p>
          <DayAvailability resource={data} />
        </>
      )}
    </QueryState>
  )
}

function DayAvailability({ resource }: { resource: ResourceWithVenue }) {
  const { timezone } = resource.venue
  const today = todayIn(timezone)
  const lastDay = addDays(today, BOOKING_WINDOW_DAYS)
  const [date, setDate] = useState(today)
  const availability = useQuery({
    queryKey: ['availability', resource.id, date],
    queryFn: () =>
      api.get<Availability>(`/resources/${resource.id}/availability?date_from=${date}`),
    // Polling stops while the browser tab is hidden.
    refetchInterval: REFRESH_MS,
    placeholderData: keepPreviousData,
  })

  return (
    <section aria-labelledby="times-heading">
      <h2 id="times-heading">Available times</h2>
      <div className="day-picker">
        <button type="button" disabled={date <= today} onClick={() => setDate(addDays(date, -1))}>
          Previous day
        </button>
        <label>
          Date
          <input
            type="date"
            value={date}
            min={today}
            max={lastDay}
            onChange={(event) => {
              // The field is empty while the user is still typing a date.
              if (event.target.value) {
                setDate(event.target.value)
              }
            }}
          />
        </label>
        <button type="button" disabled={date >= lastDay} onClick={() => setDate(addDays(date, 1))}>
          Next day
        </button>
      </div>
      <p>Times are in the venue’s time zone, {timezone}.</p>
      <div aria-live="polite" aria-busy={availability.isPlaceholderData}>
        <QueryState query={availability}>
          {({ date_from, slots }) => (
            <>
              <h3>{formatDate(date_from)}</h3>
              {slots.length === 0 ? (
                <p>No times are available on this day.</p>
              ) : (
                <ul className="slots">
                  {slots.map((slot) => (
                    <li key={slot.id}>
                      {formatTime(slot.starts_at, timezone)} – {formatTime(slot.ends_at, timezone)}
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
        </QueryState>
      </div>
      <p>Online booking is not available yet.</p>
    </section>
  )
}
