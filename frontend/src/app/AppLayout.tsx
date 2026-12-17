import { Link, Outlet } from 'react-router'

export function AppLayout() {
  return (
    <>
      <header className="site-header">
        <Link to="/" className="brand">
          SlotFlow
        </Link>
      </header>
      <main className="page">
        <Outlet />
      </main>
    </>
  )
}
