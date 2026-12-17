import { useId, type ComponentProps, type ReactNode } from 'react'

import { ApiError } from '../api/client'

function problemFor(error: Error | null, name: string): string | undefined {
  return error instanceof ApiError
    ? error.fields.find((problem) => problem.field === name)?.message
    : undefined
}

interface FieldProps {
  label: string
  name: string
  hint?: string
  /** The failed request, if any. A problem with this field is shown next to it. */
  error?: Error | null
}

export function TextField({
  label,
  hint,
  error = null,
  ...input
}: FieldProps & ComponentProps<'input'>) {
  const id = useId()
  const problem = problemFor(error, input.name)
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        aria-invalid={problem ? true : undefined}
        aria-describedby={hint || problem ? `${id}-note` : undefined}
        {...input}
      />
      <FieldNote id={`${id}-note`} hint={hint} problem={problem} />
    </div>
  )
}

export function SelectField({
  label,
  hint,
  error = null,
  children,
  ...select
}: FieldProps & ComponentProps<'select'>) {
  const id = useId()
  const problem = problemFor(error, select.name)
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <select
        id={id}
        aria-invalid={problem ? true : undefined}
        aria-describedby={hint || problem ? `${id}-note` : undefined}
        {...select}
      >
        {children}
      </select>
      <FieldNote id={`${id}-note`} hint={hint} problem={problem} />
    </div>
  )
}

function FieldNote({ id, hint, problem }: { id: string; hint?: string; problem?: string }) {
  if (!hint && !problem) {
    return null
  }
  return (
    <p id={id} className={problem ? 'problem' : 'hint'}>
      {problem ?? hint}
    </p>
  )
}

export function StatusField({ status }: { status: string }) {
  return (
    <SelectField label="Visibility" name="status" defaultValue={status}>
      <option value="active">Visible to customers</option>
      <option value="inactive">Hidden from customers</option>
    </SelectField>
  )
}

interface SubmitProps {
  children: ReactNode
  mutation: { isPending: boolean; isSuccess: boolean; error: Error | null }
  done?: string
}

/** A submit button that blocks double clicks, with the outcome beside it. */
export function Submit({ children, mutation, done }: SubmitProps) {
  return (
    <div className="submit">
      <button type="submit" disabled={mutation.isPending}>
        {mutation.isPending ? 'Please wait…' : children}
      </button>
      {mutation.error && <p role="alert">{mutation.error.message}</p>}
      {done && mutation.isSuccess && <p role="status">{done}</p>}
    </div>
  )
}

export function formText(form: FormData, name: string): string {
  const value = form.get(name)
  return typeof value === 'string' ? value : ''
}
