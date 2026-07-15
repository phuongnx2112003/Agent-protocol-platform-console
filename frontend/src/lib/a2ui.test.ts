import { describe, expect, it } from 'vitest'
import { applyA2UIMessage, contentToText, setJsonPath } from '@/lib/a2ui'

describe('A2UI helpers', () => {
  it('applies the surface lifecycle without mutating previous state', () => {
    const created = applyA2UIMessage({}, {
      createSurface: { surfaceId: 'result', catalogId: 'basic-v1' },
    })
    const updated = applyA2UIMessage(created, {
      updateComponents: {
        surfaceId: 'result',
        components: [{ id: 'title', component: 'Text', text: 'Done' }],
      },
    })
    expect(created.result.components).toEqual({})
    expect(updated.result.components.title.text).toBe('Done')
    const deleted = applyA2UIMessage(updated, { deleteSurface: { surfaceId: 'result' } })
    expect(deleted.result).toBeUndefined()
  })

  it('writes JSON pointer paths', () => {
    expect(setJsonPath({}, '/profile/name', 'Phuong')).toEqual({
      profile: { name: 'Phuong' },
    })
  })

  it('normalizes streaming content', () => {
    expect(contentToText(['Hello ', { text: 'world' }])).toBe('Hello world')
  })
})
