import { useState, type CSSProperties, type ReactNode } from 'react'
import type { A2UIComponent, A2UISurface } from '@/types'
import { Badge, Button, Card, Field, Input as UiInput, Select, Textarea } from '@/components/ui'
import { getJsonPath } from '@/lib/a2ui'

type RendererContext = {
  surface: A2UISurface
  onAction: (component: A2UIComponent, action: Record<string, unknown>) => void
  onDataChange: (path: string, value: unknown) => void
  errors: Record<string, string>
  render: (id: string, ancestors?: Set<string>) => ReactNode
}

export function A2UIRenderer({ surface, onAction, onDataChange }: {
  surface: A2UISurface
  onAction: (component: A2UIComponent, action: Record<string, unknown>) => void
  onDataChange: (path: string, value: unknown) => void
}) {
  const [errors, setErrors] = useState<Record<string, string>>({})
  const childIds = new Set(Object.values(surface.components).flatMap((component) =>
    Array.isArray(component.children) ? component.children : []))
  const roots = Object.keys(surface.components).filter((id) => !childIds.has(id))

  const render = (id: string, ancestors = new Set<string>()): ReactNode => {
    if (ancestors.has(id)) return <div key={id} className="a2ui-missing">Circular component reference: {id}</div>
    const component = surface.components[id]
    if (!component) return <div className="a2ui-missing" key={id}>Unknown component: {id}</div>
    const nextAncestors = new Set(ancestors).add(id)
    return renderRegistered(component, {
      surface,
      onAction: (actionComponent, action) => {
        const nextErrors = action.validate === false ? {} : validateSurface(surface)
        setErrors(nextErrors)
        if (Object.keys(nextErrors).length === 0) onAction(actionComponent, action)
      },
      onDataChange: (path, value) => {
        setErrors((current) => {
          if (!current[path]) return current
          const next = { ...current }
          delete next[path]
          return next
        })
        onDataChange(path, value)
      },
      errors,
      render: (childId) => render(childId, nextAncestors),
    })
  }

  return <section className="a2ui-surface">
    <div className="a2ui-surface-header"><strong>{surface.surfaceId}</strong><code>{surface.catalogId}</code></div>
    <div className="a2ui-root">{roots.map((id) => render(id))}</div>
  </section>
}

function renderRegistered(component: A2UIComponent, context: RendererContext): ReactNode {
  const { render } = context
  const children = () => (component.children ?? []).map((id) => render(id))
  const style = safeStyle(component.style)
  const id = component.id

  switch (component.component) {
    case 'Column':
    case 'Stack':
      return <div key={id} className="a2ui-column" style={{ gap: numberValue(component.gap, 12), ...style }}>{children()}</div>
    case 'Row':
      return <div key={id} className="a2ui-row" style={{ gap: numberValue(component.gap, 12), ...style }}>{children()}</div>
    case 'Grid': {
      const columns = Math.max(1, Math.min(12, Number(component.columns ?? 2)))
      return <div key={id} className="a2ui-grid" style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`, gap: numberValue(component.gap, 12), ...style }}>{children()}</div>
    }
    case 'Card':
      return <Card key={id} className="a2ui-card" style={style as CSSProperties}><div className="a2ui-card-body">{component.title ? <h3>{String(component.title)}</h3> : null}{children()}</div></Card>
    case 'Divider':
      return <hr key={id} className="a2ui-divider" style={style as CSSProperties} />
    case 'Spacer':
      return <div key={id} aria-hidden="true" style={{ height: numberValue(component.height, 16), ...style }} />
    case 'Heading': {
      const level = Math.max(1, Math.min(6, Number(component.level ?? 2))) as 1 | 2 | 3 | 4 | 5 | 6
      const text = String(component.text ?? '')
      if (level === 1) return <h1 key={id} style={style as CSSProperties}>{text}</h1>
      if (level === 2) return <h2 key={id} style={style as CSSProperties}>{text}</h2>
      if (level === 3) return <h3 key={id} style={style as CSSProperties}>{text}</h3>
      if (level === 4) return <h4 key={id} style={style as CSSProperties}>{text}</h4>
      if (level === 5) return <h5 key={id} style={style as CSSProperties}>{text}</h5>
      return <h6 key={id} style={style as CSSProperties}>{text}</h6>
    }
    case 'Text':
      return component.variant === 'title'
        ? <h3 key={id} style={style as CSSProperties}>{String(component.text ?? '')}</h3>
        : <p key={id} className={`a2ui-text a2ui-text-${String(component.variant ?? 'body')}`} style={style as CSSProperties}>{String(component.text ?? '')}</p>
    case 'Badge':
      return <Badge key={id} tone={tone(component.tone)}>{String(component.text ?? component.label ?? '')}</Badge>
    case 'Alert':
      return <div key={id} className={`a2ui-alert a2ui-alert-${tone(component.tone)}`} style={style as CSSProperties}><strong>{component.title ? String(component.title) : null}</strong><span>{String(component.text ?? '')}</span></div>
    case 'Image':
      return <img key={id} className="a2ui-image" src={safeImageSource(component.src)} alt={String(component.alt ?? '')} style={style as CSSProperties} />
    case 'Link':
      return <a key={id} href={safeLink(component.href)} target="_blank" rel="noreferrer" style={style as CSSProperties}>{String(component.label ?? component.text ?? component.href ?? '')}</a>
    case 'Input':
      return <InputComponent key={id} component={component} {...context} />
    case 'Textarea':
      return <TextareaComponent key={id} component={component} {...context} />
    case 'Select':
      return <SelectComponent key={id} component={component} {...context} />
    case 'Checkbox':
      return <CheckboxComponent key={id} component={component} {...context} />
    case 'Button': {
      const action = objectValue(component.action) ?? { name: 'submit' }
      return <Button key={id} size={component.size === 'sm' ? 'sm' : 'md'} variant={buttonVariant(component.variant)} disabled={Boolean(component.disabled)} onClick={() => context.onAction(component, action)} style={style as CSSProperties}>{String(component.label ?? component.text ?? 'Thực hiện')}</Button>
    }
    case 'Progress': {
      const value = Math.max(0, Math.min(100, Number(component.value ?? 0)))
      return <div className="a2ui-progress" key={id} style={style as CSSProperties}><div><span>{String(component.label ?? 'Progress')}</span><strong>{value}%</strong></div><progress max={100} value={value} /></div>
    }
    case 'Spinner':
      return <div key={id} className="a2ui-spinner" role="status" aria-label={String(component.label ?? 'Loading')} style={style as CSSProperties} />
    case 'List':
      return <div key={id} className="a2ui-list" style={style as CSSProperties}>{children()}</div>
    case 'Table':
      return <TableComponent key={id} component={component} style={style} />
    case 'EmptyState':
      return <div key={id} className="a2ui-empty" style={style as CSSProperties}><strong>{String(component.title ?? '')}</strong><span>{String(component.text ?? component.description ?? '')}</span>{children()}</div>
    default:
      return <div className="a2ui-missing" key={id}>Unsupported component: {component.component}</div>
  }
}

function InputComponent({ component, surface, onDataChange, errors }: RendererContext & { component: A2UIComponent }) {
  const path = String(component.path ?? `/${component.id}`)
  const inputType = ['text', 'number', 'email', 'tel', 'date', 'password', 'url'].includes(String(component.inputType)) ? String(component.inputType) : 'text'
  const value = getJsonPath(surface.dataModel, path)
  return <Field label={String(component.label ?? component.id)} hint={component.hint ? String(component.hint) : undefined} error={errors[path]}>
    <UiInput type={inputType} required={Boolean(component.required)} minLength={numberValue(component.minLength, undefined)} maxLength={numberValue(component.maxLength, undefined)} value={value == null ? '' : String(value)} placeholder={component.placeholder ? String(component.placeholder) : undefined} onChange={(event) => onDataChange(path, inputType === 'number' && event.target.value !== '' ? Number(event.target.value) : event.target.value)} />
  </Field>
}

function TextareaComponent({ component, surface, onDataChange, errors }: RendererContext & { component: A2UIComponent }) {
  const path = String(component.path ?? `/${component.id}`)
  const value = getJsonPath(surface.dataModel, path)
  return <Field label={String(component.label ?? component.id)} hint={component.hint ? String(component.hint) : undefined} error={errors[path]}>
    <Textarea required={Boolean(component.required)} rows={numberValue(component.rows, 4)} value={value == null ? '' : String(value)} placeholder={component.placeholder ? String(component.placeholder) : undefined} onChange={(event) => onDataChange(path, event.target.value)} />
  </Field>
}

function SelectComponent({ component, surface, onDataChange, errors }: RendererContext & { component: A2UIComponent }) {
  const path = String(component.path ?? `/${component.id}`)
  const value = getJsonPath(surface.dataModel, path)
  const options = Array.isArray(component.options) ? component.options : []
  return <Field label={String(component.label ?? component.id)} error={errors[path]}>
    <Select value={value == null ? '' : String(value)} onChange={(event) => onDataChange(path, event.target.value)}>
      {component.placeholder ? <option value="">{String(component.placeholder)}</option> : null}
      {options.map((option, index) => {
        const item = objectValue(option) ?? {}
        return <option key={`${String(item.value ?? index)}`} value={String(item.value ?? '')}>{String(item.label ?? item.value ?? '')}</option>
      })}
    </Select>
  </Field>
}

function CheckboxComponent({ component, surface, onDataChange, errors }: RendererContext & { component: A2UIComponent }) {
  const path = String(component.path ?? `/${component.id}`)
  const current = getJsonPath(surface.dataModel, path)
  const group = Object.values(surface.components).filter((item) => item.component === 'Checkbox' && String(item.path ?? `/${item.id}`) === path).length > 1 || component.value !== undefined
  const optionValue = component.value ?? component.optionValue ?? component.id
  const checked = group ? Array.isArray(current) && current.some((item) => String(item) === String(optionValue)) : Boolean(current)
  const update = (nextChecked: boolean) => {
    if (!group) {
      onDataChange(path, nextChecked)
      return
    }
    const values = Array.isArray(current) ? [...current] : []
    const index = values.findIndex((item) => String(item) === String(optionValue))
    if (nextChecked && index < 0) values.push(optionValue)
    if (!nextChecked && index >= 0) values.splice(index, 1)
    onDataChange(path, values)
  }
  return <label key={component.id} className="a2ui-checkbox"><input type="checkbox" checked={checked} onChange={(event) => update(event.target.checked)} /><span>{String(component.label ?? component.text ?? optionValue)}</span>{errors[path] ? <span className="field-error" role="alert">{errors[path]}</span> : null}</label>
}

function validateSurface(surface: A2UISurface): Record<string, string> {
  const errors: Record<string, string> = {}
  for (const component of Object.values(surface.components)) {
    if (!['Input', 'Textarea', 'Select', 'Checkbox'].includes(component.component)) continue
    const path = String(component.path ?? `/${component.id}`)
    const value = getJsonPath(surface.dataModel, path)
    const empty = value == null || (typeof value === 'string' && value.trim() === '')
    if (component.required && (empty || (component.component === 'Checkbox' && (Array.isArray(value) ? value.length === 0 : value !== true)))) {
      errors[path] = `${String(component.label ?? component.id)} là bắt buộc`
      continue
    }
    if (empty) continue
    const text = String(value)
    const minLength = numberValue(component.minLength, undefined)
    const maxLength = numberValue(component.maxLength, undefined)
    if (minLength !== undefined && text.length < minLength) errors[path] = `Tối thiểu ${minLength} ký tự`
    else if (maxLength !== undefined && text.length > maxLength) errors[path] = `Tối đa ${maxLength} ký tự`
    const min = numberValue(component.min, undefined)
    const max = numberValue(component.max, undefined)
    if (!errors[path] && min !== undefined && Number(value) < min) errors[path] = `Giá trị tối thiểu là ${min}`
    else if (!errors[path] && max !== undefined && Number(value) > max) errors[path] = `Giá trị tối đa là ${max}`
    if (!errors[path] && component.inputType === 'email' && !/^\S+@\S+\.\S+$/.test(text)) errors[path] = 'Email không hợp lệ'
    if (!errors[path] && typeof component.pattern === 'string') {
      try { if (!new RegExp(component.pattern).test(text)) errors[path] = String(component.patternMessage ?? 'Định dạng không hợp lệ') } catch { /* ignore invalid agent pattern */ }
    }
  }
  return errors
}

function TableComponent({ component, style }: { component: A2UIComponent; style: Record<string, string | number> }) {
  const columns = Array.isArray(component.columns) ? component.columns : []
  const rows = Array.isArray(component.rows) ? component.rows : []
  return <div className="a2ui-table-wrap" style={style as CSSProperties}><table className="a2ui-table"><thead><tr>{columns.map((column, index) => { const item = objectValue(column) ?? {}; return <th key={`${item.key ?? index}`}>{String(item.label ?? item.key ?? '')}</th> })}</tr></thead><tbody>{rows.map((row, rowIndex) => { const values = objectValue(row) ?? {}; return <tr key={rowIndex}>{columns.map((column, index) => { const item = objectValue(column) ?? {}; return <td key={`${item.key ?? index}`}>{String(values[String(item.key ?? '')] ?? '')}</td> })}</tr> })}</tbody></table></div>
}

function objectValue(value: unknown): Record<string, unknown> | null {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : null
}

function numberValue(value: unknown, fallback: number | undefined): number | undefined {
  const number = Number(value)
  return Number.isFinite(number) && value !== null && value !== undefined ? number : fallback
}

function tone(value: unknown): 'neutral' | 'success' | 'warning' | 'danger' | 'info' {
  return ['neutral', 'success', 'warning', 'danger', 'info'].includes(String(value)) ? String(value) as ReturnType<typeof tone> : 'neutral'
}

function buttonVariant(value: unknown): 'primary' | 'secondary' | 'danger' | 'ghost' {
  return ['primary', 'secondary', 'danger', 'ghost'].includes(String(value)) ? String(value) as ReturnType<typeof buttonVariant> : 'primary'
}

function safeImageSource(value: unknown): string {
  const source = String(value ?? '')
  return /^(https?:\/\/|data:image\/)/i.test(source) ? source : ''
}

function safeLink(value: unknown): string {
  const href = String(value ?? '#')
  return /^(https?:\/\/|mailto:|tel:)/i.test(href) ? href : '#'
}

function safeStyle(value: unknown): Record<string, string | number> {
  const source = objectValue(value) ?? {}
  const allowed = new Set(['color', 'backgroundColor', 'borderRadius', 'fontSize', 'fontWeight', 'textAlign', 'padding', 'margin', 'width', 'maxWidth', 'minHeight', 'justifyContent', 'alignItems', 'gridColumn', 'opacity'])
  const result: Record<string, string | number> = {}
  for (const [key, item] of Object.entries(source)) {
    if (allowed.has(key) && (typeof item === 'string' || typeof item === 'number')) result[key] = item
  }
  return result
}
