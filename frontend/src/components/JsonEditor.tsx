import { useEffect, useState } from 'react'
import { AlertTriangle, Check } from 'lucide-react'
import { Button, Textarea } from '@/components/ui'

export function JsonEditor<T>({
  value,
  onChange,
  rows = 18,
  readOnly = false,
}: {
  value: T
  onChange: (value: T) => void
  rows?: number
  readOnly?: boolean
}) {
  const [text, setText] = useState(() => JSON.stringify(value, null, 2))
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setText(JSON.stringify(value, null, 2))
    setError(null)
  }, [value])

  const apply = () => {
    try {
      const parsed = JSON.parse(text) as T
      onChange(parsed)
      setError(null)
    } catch (exception) {
      setError(exception instanceof Error ? exception.message : 'JSON không hợp lệ')
    }
  }

  return (
    <div className="json-editor">
      <Textarea
        value={text}
        rows={rows}
        spellCheck={false}
        readOnly={readOnly}
        onChange={(event) => setText(event.target.value)}
        className="code-textarea"
      />
      {!readOnly ? (
        <div className="json-editor-footer">
          <span className={error ? 'validation-error' : 'validation-ok'}>
            {error ? <><AlertTriangle size={15} />{error}</> : <><Check size={15} />JSON hợp lệ</>}
          </span>
          <Button variant="secondary" size="sm" onClick={apply}>Áp dụng JSON</Button>
        </div>
      ) : null}
    </div>
  )
}
