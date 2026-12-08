import { X } from 'lucide-react'
import { useId, useState, type ComponentProps, type ReactNode } from 'react'
import { cn } from '@/lib/utils'

const control =
  'w-full rounded-md border border-border-strong bg-background px-2.5 text-sm text-foreground placeholder:text-subtle-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background disabled:opacity-60 aria-[invalid=true]:border-destructive'

export function Button({
  variant = 'primary',
  className,
  type = 'button',
  ...props
}: ComponentProps<'button'> & { variant?: 'primary' | 'secondary' | 'ghost' | 'danger' }) {
  return (
    <button
      type={type}
      className={cn(
        'inline-flex h-8 items-center justify-center gap-1.5 rounded-md px-3 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background disabled:pointer-events-none disabled:opacity-60',
        variant === 'primary' && 'bg-primary text-primary-foreground hover:opacity-90',
        variant === 'secondary' && 'border border-border-strong hover:bg-surface-hover',
        variant === 'ghost' && 'text-muted-foreground hover:bg-surface-hover hover:text-foreground',
        variant === 'danger' && 'text-destructive hover:bg-surface-hover',
        className,
      )}
      {...props}
    />
  )
}

type FieldProps = {
  label: string
  error?: string
  hint?: string
  className?: string
  children: (props: { id: string; 'aria-invalid': boolean; 'aria-describedby': string | undefined }) => ReactNode
}

/** Label + control + per-field error. The control is given its a11y props. */
export function Field({ label, error, hint, className, children }: FieldProps) {
  const id = useId()
  const noteId = `${id}-note`
  return (
    <div className={cn('space-y-1', className)}>
      <label htmlFor={id} className="block text-sm font-medium">{label}</label>
      {children({ id, 'aria-invalid': Boolean(error), 'aria-describedby': error || hint ? noteId : undefined })}
      {error ? (
        <p id={noteId} role="alert" className="text-meta text-destructive">{error}</p>
      ) : hint ? (
        <p id={noteId} className="text-meta text-muted-foreground">{hint}</p>
      ) : null}
    </div>
  )
}

export function TextInput({ className, ...props }: ComponentProps<'input'>) {
  return <input className={cn(control, 'h-8', className)} {...props} />
}

export function TextArea({ className, ...props }: ComponentProps<'textarea'>) {
  return <textarea className={cn(control, 'min-h-20 py-1.5', className)} {...props} />
}

export function SelectInput({ className, ...props }: ComponentProps<'select'>) {
  return <select className={cn(control, 'h-8', className)} {...props} />
}

type ChipInputProps = {
  label: string
  values: string[]
  onChange: (values: string[]) => void
  error?: string
  hint?: string
  placeholder?: string
}

/** Enter or comma adds a chip; Backspace on empty input removes the last. */
export function ChipInput({ label, values, onChange, error, hint, placeholder }: ChipInputProps) {
  const [draft, setDraft] = useState('')
  const add = (raw: string) => {
    const next = raw.trim()
    if (next && !values.includes(next)) onChange([...values, next])
    setDraft('')
  }
  return (
    <Field label={label} error={error} hint={hint ?? 'Press Enter to add'}>
      {(a11y) => (
        <div className="space-y-1.5">
          {values.length > 0 && (
            <ul className="flex flex-wrap gap-1.5" aria-label={`${label} list`}>
              {values.map((value) => (
                <li key={value} className="inline-flex items-center gap-1 rounded-full bg-tone-neutral py-0.5 pl-2.5 pr-1 text-meta font-medium text-tone-neutral-foreground">
                  {value}
                  <button
                    type="button"
                    aria-label={`Remove ${value}`}
                    onClick={() => onChange(values.filter((v) => v !== value))}
                    className="grid size-4 place-items-center rounded-full hover:bg-surface-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <X className="size-3" aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          )}
          <TextInput
            {...a11y}
            value={draft}
            placeholder={placeholder}
            onChange={(event) => {
              const value = event.target.value
              if (value.endsWith(',')) add(value.slice(0, -1))
              else setDraft(value)
            }}
            onKeyDown={(event) => {
              if (event.key === 'Enter') {
                event.preventDefault()
                add(draft)
              } else if (event.key === 'Backspace' && !draft && values.length > 0) {
                onChange(values.slice(0, -1))
              }
            }}
            onBlur={() => add(draft)}
          />
        </div>
      )}
    </Field>
  )
}

type CheckGroupProps<T extends string> = {
  legend: string
  options: readonly T[]
  values: T[]
  onChange: (values: T[]) => void
  error?: string
}

export function CheckGroup<T extends string>({ legend, options, values, onChange, error }: CheckGroupProps<T>) {
  return (
    <fieldset className="space-y-1">
      <legend className="text-sm font-medium">{legend}</legend>
      <div className="flex flex-wrap gap-x-4 gap-y-1">
        {options.map((option) => (
          <label key={option} className="inline-flex items-center gap-1.5 text-sm capitalize">
            <input
              type="checkbox"
              className="size-4 accent-primary"
              checked={values.includes(option)}
              onChange={(event) =>
                onChange(event.target.checked ? [...values, option] : values.filter((v) => v !== option))
              }
            />
            {option}
          </label>
        ))}
      </div>
      {error && <p role="alert" className="text-meta text-destructive">{error}</p>}
    </fieldset>
  )
}
