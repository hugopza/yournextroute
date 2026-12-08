import { useEffect, useState } from 'react'
import { TextInput } from '@/components/ui/controls'
import { useDebouncedValue } from '@/hooks/useDebouncedValue'

type SearchInputProps = {
  label: string
  value: string
  onCommit: (value: string) => void
  placeholder?: string
  className?: string
}

/** Text filter that writes to the URL after a short pause in typing. */
export function SearchInput({ label, value, onCommit, placeholder, className }: SearchInputProps) {
  const [draft, setDraft] = useState(value)
  const debounced = useDebouncedValue(draft)

  // Follow external changes (e.g. Clear filters) without an effect.
  const [seenValue, setSeenValue] = useState(value)
  if (value !== seenValue) {
    setSeenValue(value)
    setDraft(value)
  }
  useEffect(() => {
    if (debounced !== value) onCommit(debounced)
    // Only react to the user's typing, not to external URL changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debounced])

  return (
    <TextInput
      type="search"
      aria-label={label}
      placeholder={placeholder ?? label}
      value={draft}
      onChange={(event) => setDraft(event.target.value)}
      className={className}
    />
  )
}
