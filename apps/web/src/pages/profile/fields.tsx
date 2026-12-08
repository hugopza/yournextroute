import { Plus, Trash2 } from 'lucide-react'
import type { ReactNode } from 'react'
import { Button, Field, TextArea, TextInput } from '@/components/ui/controls'

type TextFieldProps = {
  label: string
  value: string | null | undefined
  onChange: (value: string) => void
  error?: string
  hint?: string
  placeholder?: string
  className?: string
}

export function TextField({ label, value, onChange, error, hint, placeholder, className }: TextFieldProps) {
  return (
    <Field label={label} error={error} hint={hint} className={className}>
      {(a11y) => <TextInput {...a11y} value={value ?? ''} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />}
    </Field>
  )
}

export function AreaField({ label, value, onChange, error, hint, className }: TextFieldProps) {
  return (
    <Field label={label} error={error} hint={hint} className={className}>
      {(a11y) => <TextArea {...a11y} value={value ?? ''} onChange={(e) => onChange(e.target.value)} />}
    </Field>
  )
}

export function DateField(props: Omit<TextFieldProps, 'hint' | 'placeholder'>) {
  return <TextField {...props} placeholder="YYYY-MM" hint="YYYY, YYYY-MM or YYYY-MM-DD" />
}

type RepeatableProps<T> = {
  title: string
  noun: string
  description?: string
  items: T[]
  make: () => T
  onChange: (items: T[]) => void
  children: (item: T, index: number, update: (patch: Partial<T>) => void) => ReactNode
}

/** Section of add/remove cards. Each card is a labelled group. */
export function Repeatable<T>({ title, noun, description, items, make, onChange, children }: RepeatableProps<T>) {
  return (
    <section aria-labelledby={`sec-${noun}`} className="space-y-3 rounded-lg border border-border p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 id={`sec-${noun}`} className="text-base font-semibold leading-6">{title}</h2>
          {description && <p className="text-sm text-muted-foreground">{description}</p>}
        </div>
        <Button variant="secondary" onClick={() => onChange([...items, make()])}>
          <Plus className="size-4" aria-hidden="true" />
          Add {noun}
        </Button>
      </div>
      {items.length === 0 && <p className="text-sm text-muted-foreground">Nothing added yet.</p>}
      {items.map((item, index) => (
        <div key={index} role="group" aria-label={`${noun} ${index + 1}`} className="space-y-3 rounded-md bg-surface p-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-medium capitalize">{noun} {index + 1}</h3>
            <Button variant="danger" aria-label={`Remove ${noun} ${index + 1}`} onClick={() => onChange(items.filter((_, i) => i !== index))}>
              <Trash2 className="size-4" aria-hidden="true" />
              Remove
            </Button>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            {children(item, index, (patch) => onChange(items.map((current, i) => (i === index ? { ...current, ...patch } : current))))}
          </div>
        </div>
      ))}
    </section>
  )
}

export function Card({ title, description, children }: { title: string; description?: string; children: ReactNode }) {
  return (
    <section className="space-y-3 rounded-lg border border-border p-4">
      <div>
        <h2 className="text-base font-semibold leading-6">{title}</h2>
        {description && <p className="text-sm text-muted-foreground">{description}</p>}
      </div>
      <div className="grid gap-3 sm:grid-cols-2">{children}</div>
    </section>
  )
}
