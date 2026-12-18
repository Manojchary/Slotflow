import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'

import { api } from '../api/client'
import type { OwnerResourceDetail, OwnerVenue, OwnerVenueWithResources } from '../api/types'
import { formText, StatusField, Submit, TextField } from '../components/forms'
import { QueryState } from '../components/QueryState'
import { formatPrice } from '../format'
import { ResourceForm } from './ResourceForm'
import { VenueBookings } from './VenueBookings'

export function OwnerVenuePage() {
  const { venueId = '' } = useParams()
  const detail = useQuery({
    queryKey: ['owner', 'venue', venueId],
    queryFn: () =>
      api.get<OwnerVenueWithResources>(`/owner/venues/${encodeURIComponent(venueId)}`),
  })
  return (
    <>
      <p>
        <Link to="/owner/dashboard">Your venues</Link>
      </p>
      <QueryState query={detail}>
        {({ venue, resources }) => (
          <>
            <title>{`${venue.name} · SlotFlow`}</title>
            <h1>{venue.name}</h1>
            <p>Time zone: {venue.timezone}</p>
            <section>
              <h2>Courts, rooms and desks</h2>
              {resources.length === 0 ? (
                <p>Add something that customers can book.</p>
              ) : (
                <ul className="cards">
                  {resources.map((resource) => (
                    <li key={resource.id} className="card">
                      <h3>
                        <Link to={`/owner/resources/${resource.id}`}>{resource.name}</Link>
                      </h3>
                      <p>
                        {formatPrice(resource.price_paise)} for {resource.duration_minutes} minutes
                      </p>
                      {resource.status === 'inactive' && <p>Hidden from customers</p>}
                    </li>
                  ))}
                </ul>
              )}
            </section>
            <VenueBookings venueId={venue.id} />
            <NewResource venueId={venue.id} />
            <EditVenue venue={venue} />
          </>
        )}
      </QueryState>
    </>
  )
}

function NewResource({ venueId }: { venueId: string }) {
  const navigate = useNavigate()
  const create = useMutation({
    mutationFn: (details: object) =>
      api.post<OwnerResourceDetail>(`/venues/${venueId}/resources`, details),
    onSuccess: (resource) => navigate(`/owner/resources/${resource.id}`),
  })
  return (
    <section>
      <h2>Add a court, room or desk</h2>
      <ResourceForm error={create.error} onSubmit={create.mutate}>
        <Submit mutation={create}>Add and set opening hours</Submit>
      </ResourceForm>
    </section>
  )
}

function EditVenue({ venue }: { venue: OwnerVenue }) {
  const queryClient = useQueryClient()
  const update = useMutation({
    mutationFn: (changes: object) => api.put<OwnerVenue>(`/owner/venues/${venue.id}`, changes),
    onSuccess: () => queryClient.invalidateQueries(),
  })

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    update.mutate({
      name: formText(form, 'name'),
      address: formText(form, 'address'),
      status: formText(form, 'status'),
    })
  }

  return (
    <section>
      <h2>Venue details</h2>
      <form className="card narrow" onSubmit={submit}>
        <TextField
          label="Name"
          name="name"
          defaultValue={venue.name}
          maxLength={120}
          required
          error={update.error}
        />
        <TextField
          label="Address"
          name="address"
          defaultValue={venue.address}
          maxLength={300}
          required
          error={update.error}
        />
        <StatusField status={venue.status} />
        <Submit mutation={update} done="Saved.">
          Save venue
        </Submit>
      </form>
    </section>
  )
}
