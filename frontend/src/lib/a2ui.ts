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
    for (const component of value.components as A2UIComponent[]) {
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
