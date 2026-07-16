import type { A2UIComponent, A2UISurface } from '@/types'

export function contentToText(content: unknown): string {
  if (typeof content === 'string') return content
  if (Array.isArray(content)) {
    return content
      .map((item) => {
        if (typeof item === 'string') return item
        if (typeof item === 'object' && item && 'text' in item) return String(item.text)
        return ''
      })
      .join('')
  }
  return ''
}

export function setJsonPath(current: unknown, path: string, value: unknown): unknown {
  if (!path || path === '/') return value
  const root = current && typeof current === 'object'
    ? structuredClone(current) as Record<string, unknown>
    : {}
  const parts = path
    .split('/')
    .filter(Boolean)
    .map((part) => part.replace(/~1/g, '/').replace(/~0/g, '~'))
  let cursor = root
  parts.forEach((part, index) => {
    if (index === parts.length - 1) {
      cursor[part] = value
      return
    }
    const next = cursor[part]
    if (!next || typeof next !== 'object' || Array.isArray(next)) cursor[part] = {}
    cursor = cursor[part] as Record<string, unknown>
  })
  return root
}

export function getJsonPath(current: unknown, path: string): unknown {
  if (!path || path === '/') return current
  const parts = path
    .split('/')
    .filter(Boolean)
    .map((part) => part.replace(/~1/g, '/').replace(/~0/g, '~'))
  let cursor = current
  for (const part of parts) {
    if (!cursor || typeof cursor !== 'object' || Array.isArray(cursor)) return undefined
    cursor = (cursor as Record<string, unknown>)[part]
  }
  return cursor
}

export function normalizeA2UIComponents(values: unknown[]): A2UIComponent[] {
  const flattened: A2UIComponent[] = []
  for (const value of values) {
    if (!value || typeof value !== 'object' || Array.isArray(value)) continue
    const raw = value as Record<string, unknown>
    const props = raw.props && typeof raw.props === 'object' && !Array.isArray(raw.props)
      ? raw.props as Record<string, unknown>
      : {}
    const component = { ...props, ...raw } as Record<string, unknown>
    delete component.props
    const children = Array.isArray(component.children) ? component.children : []
    const childIds: string[] = []
    const descendants: A2UIComponent[] = []
    for (const child of children) {
      if (typeof child === 'string') {
        childIds.push(child)
      } else {
        const normalized = normalizeA2UIComponents([child])
        if (normalized[0]?.id) childIds.push(normalized[0].id)
        descendants.push(...normalized)
      }
    }
    if (children.length) component.children = childIds
    if (component.component === 'Button' && !component.label) {
      component.label = component.text ?? 'Thực hiện'
    }
    if (typeof component.id !== 'string' || typeof component.component !== 'string') continue
    flattened.push(component as A2UIComponent, ...descendants)
  }
  return flattened
}

export function applyA2UIMessage(
  surfaces: Record<string, A2UISurface>,
  message: Record<string, any>,
): Record<string, A2UISurface> {
  if (message.createSurface) {
    const value = message.createSurface
    return {
      ...surfaces,
      [value.surfaceId]: {
        surfaceId: value.surfaceId,
        catalogId: value.catalogId,
        components: {},
        dataModel: {},
        theme: value.theme,
      },
    }
  }
  if (message.updateComponents) {
    const value = message.updateComponents
    const surface = surfaces[value.surfaceId]
    if (!surface) return surfaces
    const nextComponents = { ...surface.components }
    for (const component of normalizeA2UIComponents(value.components as unknown[])) {
      nextComponents[component.id] = component
    }
    return {
      ...surfaces,
      [value.surfaceId]: { ...surface, components: nextComponents },
    }
  }
  if (message.updateDataModel) {
    const value = message.updateDataModel
    const surface = surfaces[value.surfaceId]
    if (!surface) return surfaces
    return {
      ...surfaces,
      [value.surfaceId]: {
        ...surface,
        dataModel: setJsonPath(surface.dataModel, value.path, value.value),
      },
    }
  }
  if (message.deleteSurface) {
    const next = { ...surfaces }
    delete next[message.deleteSurface.surfaceId]
    return next
  }
  return surfaces
}
