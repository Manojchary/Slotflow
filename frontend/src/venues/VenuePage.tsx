import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router'

import { api } from '../api/client'
import type { VenueWithResources } from '../api/types'
import { QueryState } from '../components/QueryState'
import { formatPrice } from '../format'

export function VenuePage() {
  const { venueId = '' } = useParams()
  const detail = useQuery({
    queryKey: ['venue', venueId],
    queryFn: () => api.get<VenueWithResources>(`/venues/${encodeURIComponent(venueId)}`),
  })
  return (
    <>
      <p>
        <Link to="/">All venues</Link>
      </p>
      <QueryState query={detail}>
        {({ venue, resources }) => (
          <>
            <title>{`${venue.name} · SlotFlow`}</title>
            <h1>{venue.name}</h1>
            <p>{venue.address}</p>
            {resources.length === 0 ? (
              <p>Nothing can be booked here yet.</p>
            ) : (
              <ul className="cards">
                {resources.map((resource) => (
                  <li key={resource.id} className="card">
                    <h2>
                      <Link to={`/resources/${resource.id}`}>{resource.name}</Link>
                    </h2>
                    <p>
                      {formatPrice(resource.price_paise)} for {resource.duration_minutes} minutes
                    </p>
                    <p>Capacity: {resource.capacity}</p>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </QueryState>
    </>
  )
}
