import { keepPreviousData, useMutation, useQuery } from '@tanstack/react-query'
import type { FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'

import { api } from '../api/client'
import type { OwnerVenue, Page } from '../api/types'
import { formText, SelectField, Submit, TextField } from '../components/forms'
import { Pager, QueryState, usePageQuery } from '../components/QueryState'

export function OwnerDashboardPage() {
  const { page, query } = usePageQuery()
  const venues = useQuery({
    queryKey: ['owner', 'venues', page],
    queryFn: () => api.get<Page<OwnerVenue>>(`/owner/venues?${query}`),
    placeholderData: keepPreviousData,
  })
  return (
    <>
      <title>Your venues · SlotFlow</title>
      <h1>Your venues</h1>
      <QueryState query={venues}>
        {({ items, total }) => (
          <>
            {items.length === 0 ? (
              <p>You have no venues yet. Add your first one below.</p>
            ) : (
              <ul className="cards">
                {items.map((venue) => (
                  <li key={venue.id} className="card">
                    <h2>
                      <Link to={`/owner/venues/${venue.id}`}>{venue.name}</Link>
                    </h2>
                    <p>{venue.address}</p>
                    {venue.status === 'inactive' && <p>Hidden from customers</p>}
                  </li>
                ))}
              </ul>
            )}
            <Pager page={page} total={total} />
          </>
        )}
      </QueryState>
      <NewVenueForm />
    </>
  )
}

function NewVenueForm() {
  const navigate = useNavigate()
  const timezones = useQuery({
    queryKey: ['timezones'],
    queryFn: () => api.get<string[]>('/timezones'),
    staleTime: Infinity,
  })
  const create = useMutation({
    mutationFn: (venue: object) => api.post<OwnerVenue>('/owner/venues', venue),
    onSuccess: (venue) => navigate(`/owner/venues/${venue.id}`),
  })

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    create.mutate({
      name: formText(form, 'name'),
      address: formText(form, 'address'),
      timezone: formText(form, 'timezone'),
    })
  }

  return (
    <section>
      <h2>Add a venue</h2>
      <QueryState query={timezones}>
        {(names) => (
          <form className="card narrow" onSubmit={submit}>
            <TextField label="Name" name="name" maxLength={120} required error={create.error} />
            <TextField
              label="Address"
              name="address"
              maxLength={300}
              required
              error={create.error}
            />
            <SelectField
              label="Time zone"
              name="timezone"
              defaultValue="Asia/Kolkata"
              hint="This cannot be changed later."
              error={create.error}
            >
              {names.map((name) => (
                <option key={name}>{name}</option>
              ))}
            </SelectField>
            <Submit mutation={create}>Add venue</Submit>
          </form>
        )}
      </QueryState>
    </section>
  )
}
