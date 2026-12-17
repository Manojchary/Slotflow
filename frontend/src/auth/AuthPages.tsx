import { useMutation, useQueryClient } from '@tanstack/react-query'
import type { FormEvent } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router'

import { api } from '../api/client'
import type { User } from '../api/types'
import { formText, Submit, TextField } from '../components/forms'
import { changeUser, useSession } from './session'

interface Credentials {
  email: string
  password: string
}

function readCredentials(event: FormEvent<HTMLFormElement>): Credentials {
  event.preventDefault()
  const form = new FormData(event.currentTarget)
  return { email: formText(form, 'email'), password: formText(form, 'password') }
}

/** The page that sent the visitor here. Only pages of this app can set it. */
function useReturnPath(): string {
  const state: unknown = useLocation().state
  if (typeof state === 'object' && state !== null && 'from' in state) {
    return typeof state.from === 'string' ? state.from : '/'
  }
  return '/'
}

export function LoginPage() {
  const session = useSession()
  const queryClient = useQueryClient()
  const returnPath = useReturnPath()
  const { state } = useLocation()
  const login = useMutation({
    mutationFn: (credentials: Credentials) => api.post<User>('/auth/login', credentials),
    onSuccess: (user) => {
      changeUser(queryClient, user)
    },
  })

  if (session.data) {
    return <Navigate to={returnPath} replace />
  }
  return (
    <>
      <title>Log in · SlotFlow</title>
      <h1>Log in</h1>
      <form className="card narrow" onSubmit={(event) => login.mutate(readCredentials(event))}>
        <TextField
          label="Email"
          name="email"
          type="email"
          autoComplete="email"
          required
          error={login.error}
        />
        <TextField
          label="Password"
          name="password"
          type="password"
          autoComplete="current-password"
          required
          error={login.error}
        />
        <Submit mutation={login}>Log in</Submit>
      </form>
      <p>
        New here?{' '}
        <Link to="/register" state={state}>
          Create an account
        </Link>
      </p>
    </>
  )
}

export function RegisterPage() {
  const session = useSession()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const returnPath = useReturnPath()
  const { state } = useLocation()
  const register = useMutation({
    mutationFn: async (credentials: Credentials) => {
      await api.post<User>('/auth/register', credentials)
      return api.post<User>('/auth/login', credentials)
    },
    onSuccess: (user) => {
      changeUser(queryClient, user)
      void navigate(returnPath, { replace: true })
    },
  })

  if (session.data) {
    return <Navigate to={returnPath} replace />
  }
  return (
    <>
      <title>Create an account · SlotFlow</title>
      <h1>Create an account</h1>
      <form className="card narrow" onSubmit={(event) => register.mutate(readCredentials(event))}>
        <TextField
          label="Email"
          name="email"
          type="email"
          autoComplete="email"
          required
          error={register.error}
        />
        <TextField
          label="Password"
          name="password"
          type="password"
          autoComplete="new-password"
          minLength={12}
          maxLength={128}
          required
          hint="Use at least 12 characters."
          error={register.error}
        />
        <Submit mutation={register}>Create account</Submit>
      </form>
      <p>
        Already registered?{' '}
        <Link to="/login" state={state}>
          Log in
        </Link>
      </p>
    </>
  )
}
