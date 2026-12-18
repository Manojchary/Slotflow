import type { UseQueryResult } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { useSearchParams } from 'react-router'

import { ApiError } from '../api/client'

interface QueryStateProps<Data> {
  query: UseQueryResult<Data>
  children: (data: Data) => ReactNode
}

/** Show loading and error states the same way everywhere. Pages handle only their data. */
export function QueryState<Data>({ query, children }: QueryStateProps<Data>) {
  if (query.data !== undefined) {
    return <>{children(query.data)}</>
  }
  if (query.isPending) {
    return <p role="status">Loading…</p>
  }
  return (
    <div role="alert">
      <p>{query.error?.message}</p>
      {!(query.error instanceof ApiError && query.error.status === 404) && (
        <button type="button" onClick={() => void query.refetch()}>
          Try again
        </button>
      )}
    </div>
  )
}

const PAGE_SIZE = 20

/** The page number lives in the address, so that links and the back button work. */
export function usePageQuery(): { page: number; query: string } {
  const [params] = useSearchParams()
  const requested = Number(params.get('page'))
  const page = Number.isInteger(requested) && requested > 0 ? Math.min(requested, 5000) : 1
  return { page, query: `limit=${PAGE_SIZE}&offset=${(page - 1) * PAGE_SIZE}` }
}

export function Pager({ page, total }: { page: number; total: number }) {
  const [, setParams] = useSearchParams()
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE))
  if (pages === 1 && page === 1) {
    return null
  }
  const show = (next: number) => {
    setParams((params) => {
      params.set('page', String(next))
      return params
    })
  }
  return (
    <nav className="pager" aria-label="Pages">
      <button type="button" disabled={page <= 1} onClick={() => show(Math.min(page - 1, pages))}>
        Previous
      </button>
      <span>
        Page {page} of {pages}
      </span>
      <button type="button" disabled={page >= pages} onClick={() => show(page + 1)}>
        Next
      </button>
    </nav>
  )
}
