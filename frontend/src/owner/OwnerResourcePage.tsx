import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams } from 'react-router'

import { api } from '../api/client'
import type { OwnerResourceDetail } from '../api/types'
import { Submit } from '../components/forms'
import { QueryState } from '../components/QueryState'
import { OpeningHoursForm } from './OpeningHoursForm'
import { ResourceForm } from './ResourceForm'

export function OwnerResourcePage() {
  const { resourceId = '' } = useParams()
  const detail = useQuery({
    queryKey: ['owner', 'resource', resourceId],
    queryFn: () =>
      api.get<OwnerResourceDetail>(`/owner/resources/${encodeURIComponent(resourceId)}`),
    // A refresh in the background must not disturb a half-edited form.
    refetchOnWindowFocus: false,
  })
  return (
    <QueryState query={detail}>
      {(resource) => (
        <>
          <title>{`${resource.name} · SlotFlow`}</title>
          <p>
            <Link to={`/owner/venues/${resource.venue.id}`}>{resource.venue.name}</Link>
          </p>
          <h1>{resource.name}</h1>
          {resource.status === 'active' && resource.venue.status === 'active' ? (
            <p>
              <Link to={`/resources/${resource.id}`}>See the customer page</Link>
            </p>
          ) : (
            <p>Hidden from customers</p>
          )}
          <section>
            <h2>Opening hours</h2>
            <OpeningHoursForm resource={resource} />
          </section>
          <EditResource resource={resource} />
        </>
      )}
    </QueryState>
  )
}

function EditResource({ resource }: { resource: OwnerResourceDetail }) {
  const queryClient = useQueryClient()
  const update = useMutation({
    mutationFn: (details: object) =>
      api.put<OwnerResourceDetail>(`/owner/resources/${resource.id}`, details),
    onSuccess: () => queryClient.invalidateQueries(),
  })
  return (
    <section>
      <h2>Details</h2>
      <ResourceForm resource={resource} error={update.error} onSubmit={update.mutate}>
        <Submit mutation={update} done="Saved.">
          Save details
        </Submit>
      </ResourceForm>
    </section>
  )
}
