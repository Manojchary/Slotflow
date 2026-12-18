import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router'

import { api } from '../api/client'
import type { Availability, ResourceWithVenue } from '../api/types'
import { useSession } from '../auth/session'
import { createHold, isFinalRefusal } from '../bookings/hold'
import { QueryState } from '../components/QueryState'
import { addDays, formatDate, formatPrice, formatTime, isDate, todayIn } from '../format'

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
  // The day is in the address, so it survives a reload and a visit to the login page.
  const [params, setParams] = useSearchParams()
  const requested = params.get('date') ?? ''
  const date = isDate(requested) && requested >= today && requested <= lastDay ? requested : today
  const setDate = (next: string) => {
    setParams({ date: next }, { replace: true, preventScrollReset: true })
  }
  const availability = useQuery({
    queryKey: ['availability', resource.id, date],
    queryFn: () =>
      api.get<Availability>(`/resources/${resource.id}/availability?date_from=${date}`),
    // Polling stops while the browser tab is hidden, and when this page closes.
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
      <QueryState query={availability}>
        {(day) => (
          <SlotPicker
            // Another day starts with nothing chosen.
            key={day.date_from}
            resource={resource}
            day={day}
            isLoading={availability.isPlaceholderData}
          />
        )}
      </QueryState>
    </section>
  )
}

interface SlotPickerProps {
  resource: ResourceWithVenue
  day: Availability
  /** True while the slots of another day are still on their way. */
  isLoading: boolean
}

function SlotPicker({ resource, day, isLoading }: SlotPickerProps) {
  const { timezone } = resource.venue
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const { pathname, search } = useLocation()
  const { data: user } = useSession()
  const [chosenId, setChosenId] = useState('')
  const hold = useMutation({
    mutationFn: createHold,
    onSuccess: (booking) => navigate(`/checkout/${booking.id}`),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ['availability', resource.id] })
      void queryClient.invalidateQueries({ queryKey: ['bookings'] })
    },
  })
  const chosen = day.slots.find((slot) => slot.id === chosenId)
  // The unanswered attempt may have taken this time off the list, so it must stay repeatable.
  const isUnanswered = hold.error !== null && !isFinalRefusal(hold.error)

  function submit(event: FormEvent) {
    event.preventDefault()
    if (chosen || isUnanswered) {
      hold.mutate(chosenId)
    }
  }

  return (
    <form onSubmit={submit} aria-busy={isLoading}>
      {day.slots.length === 0 ? (
        <>
          <h3>{formatDate(day.date_from)}</h3>
          <p role="status">No times are available on this day.</p>
        </>
      ) : (
        <fieldset className="slots" disabled={isLoading || hold.isPending}>
          <legend>{formatDate(day.date_from)}</legend>
          {day.slots.map((slot) => (
            <label key={slot.id}>
              <input
                type="radio"
                name="slot"
                value={slot.id}
                checked={slot.id === chosenId}
                onChange={() => {
                  hold.reset()
                  setChosenId(slot.id)
                }}
              />
              {formatTime(slot.starts_at, timezone)} – {formatTime(slot.ends_at, timezone)}
            </label>
          ))}
        </fieldset>
      )}
      {hold.error && <p role="alert">{hold.error.message}</p>}
      {chosenId && !chosen && !hold.error && !hold.isPending && !hold.isSuccess && (
        <p role="alert">The time you chose is no longer available. Please choose another.</p>
      )}
      {user === null && (
        <p>
          <Link to="/login" state={{ from: pathname + search }}>
            Log in
          </Link>{' '}
          or{' '}
          <Link to="/register" state={{ from: pathname + search }}>
            create an account
          </Link>{' '}
          to book a time.
        </p>
      )}
      {user && (day.slots.length > 0 || hold.isPending || isUnanswered) && (
        <>
          <div className="submit">
            <button
              type="submit"
              disabled={(!chosen && !isUnanswered) || isLoading || hold.isPending}
            >
              {hold.isPending ? 'Please wait…' : isUnanswered ? 'Try again' : 'Hold this time'}
            </button>
          </div>
          <p>We keep the time for you for up to 5 minutes while you pay.</p>
        </>
      )}
    </form>
  )
}
