import { X } from 'lucide-react'
import { useState } from 'react'
import { Input } from '@/components/ui'

export function TagInput({ value, onChange, suggestions = [], placeholder = 'Nhập giá trị và Enter' }: {
  value: string[]
  onChange: (value: string[]) => void
  suggestions?: string[]
  placeholder?: string
}) {
  const [draft, setDraft] = useState('')

  const add = (raw: string) => {
    const next = raw.trim()
    if (!next || value.includes(next)) return
    onChange([...value, next])
    setDraft('')
  }

  return (
    <div className="tag-input-wrap">
      <div className="tag-list">
        {value.map((item) => (
          <span className="tag" key={item}>
            {item}
            <button type="button" aria-label={`Xóa ${item}`} onClick={() => onChange(value.filter((entry) => entry !== item))}>
              <X size={13} />
            </button>
          </span>
        ))}
      </div>
      <Input
        value={draft}
        list={suggestions.length ? `suggestions-${placeholder.replace(/\W/g, '')}` : undefined}
        placeholder={placeholder}
        onChange={(event) => setDraft(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter' || event.key === ',') {
            event.preventDefault()
            add(draft)
          }
        }}
        onBlur={() => add(draft)}
      />
      {suggestions.length ? (
        <datalist id={`suggestions-${placeholder.replace(/\W/g, '')}`}>
          {suggestions.filter((item) => !value.includes(item)).map((item) => <option key={item} value={item} />)}
        </datalist>
      ) : null}
    </div>
  )
}
