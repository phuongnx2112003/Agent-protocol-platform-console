import { Plus, Trash2 } from 'lucide-react'
import { Button, Input } from '@/components/ui'

export function KeyValueEditor({
  value,
  onChange,
  disabled = false,
  keyPlaceholder = 'Tên',
  valuePlaceholder = 'Giá trị',
}: {
  value: Record<string, string>
  onChange: (value: Record<string, string>) => void
  disabled?: boolean
  keyPlaceholder?: string
  valuePlaceholder?: string
}) {
  const entries = Object.entries(value)
  const update = (index: number, key: string, nextValue: string) => {
    const next = entries.map((item, position) => position === index ? [key, nextValue] : item)
    onChange(Object.fromEntries(next.filter(([name]) => name.trim())))
  }
  return (
    <div className="key-value-editor">
      {entries.map(([key, itemValue], index) => (
        <div className="key-value-row" key={`${key}-${index}`}>
          <Input disabled={disabled} value={key} placeholder={keyPlaceholder} onChange={(event) => update(index, event.target.value, itemValue)} />
          <Input disabled={disabled} value={itemValue} placeholder={valuePlaceholder} onChange={(event) => update(index, key, event.target.value)} />
          <Button type="button" variant="ghost" disabled={disabled} aria-label={`Xóa ${key}`} onClick={() => onChange(Object.fromEntries(entries.filter((_, position) => position !== index)))}><Trash2 size={15} /></Button>
        </div>
      ))}
      <Button type="button" size="sm" variant="secondary" disabled={disabled} onClick={() => onChange({ ...value, [`NEW_${entries.length + 1}`]: '' })}><Plus size={14} />Thêm dòng</Button>
    </div>
  )
}
