import { Link, Outlet } from 'react-router'

import { canManageVenues, useLogout, useSession } from '../auth/session'

export function AppLayout() {
  return (
    <>
      <header className="site-header">
        <Link to="/" className="brand">
          SlotFlow
        </Link>
        <AccountMenu />
      </header>
      <main className="page">
        <Outlet />
      </main>
    </>
  )
}

function AccountMenu() {
  const { data: user } = useSession()
  const logout = useLogout()
  if (user === undefined) {
    return null
  }
  return (
    <nav aria-label="Account">
      {user ? (
        <>
          {canManageVenues(user) && <Link to="/owner/dashboard">Your venues</Link>}
          <span>{user.email}</span>
          <button
            type="button"
            className="secondary"
            disabled={logout.isPending}
            onClick={() => logout.mutate()}
          >
            Log out
          </button>
        </>
      ) : (
        <>
          <Link to="/login">Log in</Link>
          <Link to="/register">Create account</Link>
        </>
      )}
    </nav>
  )
}
