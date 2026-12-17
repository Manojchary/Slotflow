import type { RouteObject } from 'react-router'

import { AppLayout } from '../app/AppLayout'
import { LoginPage, RegisterPage } from '../auth/AuthPages'
import { RequireOwner } from '../auth/RequireOwner'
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
        element: <RequireOwner />,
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
