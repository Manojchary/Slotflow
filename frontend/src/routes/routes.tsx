import type { RouteObject } from 'react-router'

import { AdminPage } from '../admin/AdminPage'
import { AppLayout } from '../app/AppLayout'
import { LoginPage, RegisterPage } from '../auth/AuthPages'
import { RequireUser } from '../auth/RequireUser'
import { canManageVenues, isAdmin } from '../auth/session'
import { CheckoutPage } from '../bookings/CheckoutPage'
import { MyBookingsPage } from '../bookings/MyBookingsPage'
import { OwnerDashboardPage } from '../owner/OwnerDashboardPage'
import { OwnerResourcePage } from '../owner/OwnerResourcePage'
import { OwnerVenuePage } from '../owner/OwnerVenuePage'
import { ResourcePage } from '../venues/ResourcePage'
import { VenueListPage } from '../venues/VenueListPage'
import { VenuePage } from '../venues/VenuePage'
import { NotFoundPage } from './NotFoundPage'

export const routes: RouteObject[] = [
  {
    element: <AppLayout />,
    children: [
      { path: '/', element: <VenueListPage /> },
      { path: '/login', element: <LoginPage /> },
      { path: '/register', element: <RegisterPage /> },
      { path: '/venues/:venueId', element: <VenuePage /> },
      { path: '/resources/:resourceId', element: <ResourcePage /> },
      {
        element: <RequireUser />,
        children: [
          { path: '/checkout/:bookingId', element: <CheckoutPage /> },
          { path: '/my-bookings', element: <MyBookingsPage /> },
        ],
      },
      {
        element: (
          <RequireUser
            allow={isAdmin}
            refusal={{ title: 'Administrators only', text: 'Your account cannot open this page.' }}
          />
        ),
        children: [{ path: '/admin', element: <AdminPage /> }],
      },
      {
        element: (
          <RequireUser
            allow={canManageVenues}
            refusal={{
              title: 'Owners only',
              text: 'Your account cannot manage venues. Ask an administrator for owner access.',
            }}
          />
        ),
        children: [
          { path: '/owner/dashboard', element: <OwnerDashboardPage /> },
          { path: '/owner/venues/:venueId', element: <OwnerVenuePage /> },
          { path: '/owner/resources/:resourceId', element: <OwnerResourcePage /> },
        ],
      },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
]
