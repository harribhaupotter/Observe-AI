import { useState } from 'react'

const KEY = 'autoresolve.operator'

/**
 * The API has no authentication; actions are attributed to a name the
 * operator types once and that is kept in localStorage.
 */
export function useOperator(): [string, (name: string) => void] {
  const [name, setName] = useState(() => localStorage.getItem(KEY) ?? '')
  const save = (value: string) => {
    const trimmed = value.trim()
    setName(trimmed)
    if (trimmed) localStorage.setItem(KEY, trimmed)
    else localStorage.removeItem(KEY)
  }
  return [name || 'operator', save]
}
