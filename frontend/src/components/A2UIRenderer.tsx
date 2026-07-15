import type { A2UIComponent, A2UISurface } from '@/types'
import { Button, Card } from '@/components/ui'

export function A2UIRenderer({ surface, onAction }: {
  surface: A2UISurface
  onAction: (component: A2UIComponent, action: Record<string, unknown>) => void
}) {
  const childIds = new Set(
    Object.values(surface.components).flatMap((component) => Array.isArray(component.children) ? component.children : []),
  )
  const roots = Object.keys(surface.components).filter((id) => !childIds.has(id))

  const renderComponent = (id: string): React.ReactNode => {
    const component = surface.components[id]
    if (!component) return <div className="a2ui-missing" key={id}>Unknown component: {id}</div>
    const children = (component.children ?? []).map(renderComponent)

    switch (component.component) {
      case 'Column':
        return <div key={id} className="a2ui-column" style={{ gap: Number(component.gap ?? 12) }}>{children}</div>
      case 'Row':
        return <div key={id} className="a2ui-row" style={{ gap: Number(component.gap ?? 12) }}>{children}</div>
      case 'Card':
        return <Card key={id} className="a2ui-card">{component.title ? <h3>{String(component.title)}</h3> : null}{children}</Card>
      case 'Text':
        return component.variant === 'title'
          ? <h3 key={id}>{String(component.text ?? '')}</h3>
          : <p key={id} className={`a2ui-text a2ui-text-${String(component.variant ?? 'body')}`}>{String(component.text ?? '')}</p>
      case 'Button': {
        const action = (component.action && typeof component.action === 'object' ? component.action : { name: 'submit' }) as Record<string, unknown>
        return <Button key={id} variant={component.variant === 'secondary' ? 'secondary' : 'primary'} onClick={() => onAction(component, action)}>{String(component.label ?? 'Thực hiện')}</Button>
      }
      case 'Progress': {
        const value = Math.max(0, Math.min(100, Number(component.value ?? 0)))
        return <div className="a2ui-progress" key={id}><div><span>{String(component.label ?? 'Progress')}</span><strong>{value}%</strong></div><progress max={100} value={value} /></div>
      }
      default:
        return <div className="a2ui-missing" key={id}>Unsupported component: {component.component}</div>
    }
  }

  return (
    <section className="a2ui-surface">
      <div className="a2ui-surface-header"><strong>{surface.surfaceId}</strong><code>{surface.catalogId}</code></div>
      {roots.map(renderComponent)}
    </section>
  )
}
