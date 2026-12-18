import { useEffect, useRef } from 'react'
import { Link, Outlet, ScrollRestoration, useLocation } from 'react-router'

import { canManageVenues, isAdmin, useLogout, useSession } from '../auth/session'

export function AppLayout() {
  const { pathname } = useLocation()
  const main = useRef<HTMLElement>(null)
  const shownPath = useRef(pathname)
  useEffect(() => {
    // Browsers move the focus when a page loads. Links inside this app have to do it themselves.
    if (shownPath.current !== pathname) {
      shownPath.current = pathname
      main.current?.focus({ preventScroll: true })
    }
  }, [pathname])
  return (
    <>
      <header className="site-header">
        <Link to="/" className="brand">
          SlotFlow
        </Link>
        <AccountMenu />
      </header>
      <main className="page" ref={main} tabIndex={-1}>
        <Outlet />
      </main>
      <ScrollRestoration />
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
          <Link to="/my-bookings">My bookings</Link>
          {canManageVenues(user) && <Link to="/owner/dashboard">Your venues</Link>}
          {isAdmin(user) && <Link to="/admin">Admin</Link>}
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
