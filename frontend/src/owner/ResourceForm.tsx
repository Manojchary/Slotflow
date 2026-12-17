import { useState, type FormEvent, type ReactNode } from 'react'

import type { OwnerResource } from '../api/types'
import { formText, StatusField, TextField } from '../components/forms'
import { paiseToRupees, rupeesToPaise } from '../format'

interface ResourceFormProps {
  /** The resource to edit. Without it, the form describes a new one. */
  resource?: OwnerResource
  error: Error | null
  onSubmit: (details: object) => void
  children: ReactNode
}

export function ResourceForm({ resource, error, onSubmit, children }: ResourceFormProps) {
  const [priceProblem, setPriceProblem] = useState(false)

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const price = rupeesToPaise(formText(form, 'price_paise'))
    setPriceProblem(price === null)
    if (price === null) {
      return
    }
    onSubmit({
      name: formText(form, 'name'),
      duration_minutes: Number(formText(form, 'duration_minutes')),
      capacity: Number(formText(form, 'capacity')),
      price_paise: price,
      ...(resource && { status: formText(form, 'status') }),
    })
  }

  return (
    <form className="card narrow" onSubmit={submit}>
      <TextField
        label="Name"
        name="name"
        defaultValue={resource?.name}
        maxLength={120}
        required
        hint="For example, Court 1 or Meeting room A."
        error={error}
      />
      <TextField
        label="Slot length in minutes"
        name="duration_minutes"
        type="number"
        min={15}
        max={1440}
        step={5}
        defaultValue={resource?.duration_minutes ?? 60}
        required
        hint={resource && 'A new length replaces all future slots.'}
        error={error}
      />
      <TextField
        label="Capacity"
        name="capacity"
        type="number"
        min={1}
        max={10000}
        defaultValue={resource?.capacity ?? 1}
        required
        hint="For information only. One booking takes the whole slot."
        error={error}
      />
      <TextField
        label="Price per slot in rupees"
        name="price_paise"
        inputMode="decimal"
        defaultValue={resource && paiseToRupees(resource.price_paise)}
        required
        error={error}
      />
      {priceProblem && <p role="alert">Enter a price such as 499 or 499.50.</p>}
      {resource && <StatusField status={resource.status} />}
      {children}
    </form>
  )
}
