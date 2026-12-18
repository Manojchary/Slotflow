import { Navigate, Outlet, useLocation } from 'react-router'

import type { User } from '../api/types'
import { QueryState } from '../components/QueryState'
import { useSession } from './session'

interface RequireUserProps {
  /** Who may see the pages. Without it, everyone who is logged in. */
  allow?: (user: User) => boolean
  refusal?: { title: string; text: string }
}

/** Keeps other visitors out of pages they cannot use. The API enforces the real rules. */
export function RequireUser({ allow, refusal }: RequireUserProps) {
  const session = useSession()
  const { pathname, search } = useLocation()
  return (
    <QueryState query={session}>
      {(user) => {
        if (!user) {
          return <Navigate to="/login" replace state={{ from: pathname + search }} />
        }
        if (allow && !allow(user)) {
          return (
            <>
              <h1>{refusal?.title}</h1>
              <p>{refusal?.text}</p>
            </>
          )
        }
        return <Outlet />
      }}
    </QueryState>
  )
}
