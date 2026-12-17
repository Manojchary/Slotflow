import { Navigate, Outlet, useLocation } from 'react-router'

import { QueryState } from '../components/QueryState'
import { canManageVenues, useSession } from './session'

/** Keeps other visitors out of pages they cannot use. The API enforces the real rules. */
export function RequireOwner() {
  const session = useSession()
  const { pathname } = useLocation()
  return (
    <QueryState query={session}>
      {(user) => {
        if (!user) {
          return <Navigate to="/login" replace state={{ from: pathname }} />
        }
        if (!canManageVenues(user)) {
          return (
            <>
              <h1>Owners only</h1>
              <p>Your account cannot manage venues. Ask an administrator for owner access.</p>
            </>
          )
        }
        return <Outlet />
      }}
    </QueryState>
  )
}
