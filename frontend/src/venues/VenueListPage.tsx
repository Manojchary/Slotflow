import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'

import { api } from '../api/client'
import type { Page, Venue } from '../api/types'
import { Pager, QueryState, usePageQuery } from '../components/QueryState'

export function VenueListPage() {
  const { page, query } = usePageQuery()
  const venues = useQuery({
    queryKey: ['venues', page],
    queryFn: () => api.get<Page<Venue>>(`/venues?${query}`),
    placeholderData: keepPreviousData,
  })
  return (
    <>
      <title>SlotFlow</title>
      <h1>Find a venue</h1>
      <QueryState query={venues}>
        {({ items, total }) => (
          <>
            {items.length === 0 ? (
              <p>There are no venues here yet.</p>
            ) : (
              <ul className="cards">
                {items.map((venue) => (
                  <li key={venue.id} className="card">
                    <h2>
                      <Link to={`/venues/${venue.id}`}>{venue.name}</Link>
                    </h2>
                    <p>{venue.address}</p>
                  </li>
                ))}
              </ul>
            )}
            <Pager page={page} total={total} />
          </>
        )}
      </QueryState>
    </>
  )
}
