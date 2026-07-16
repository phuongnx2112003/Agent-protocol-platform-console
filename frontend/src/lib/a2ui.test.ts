import { describe, expect, it } from 'vitest'
import { applyA2UIMessage, contentToText, getJsonPath, setJsonPath } from '@/lib/a2ui'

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
    const value = setJsonPath({}, '/profile/name', 'Phuong')
    expect(value).toEqual({
      profile: { name: 'Phuong' },
    })
    expect(getJsonPath(value, '/profile/name')).toBe('Phuong')
  })

  it('normalizes nested props children instead of rendering a blank surface', () => {
    const created = applyA2UIMessage({}, {
      createSurface: { surfaceId: 'order', catalogId: 'basic-v1' },
    })
    const updated = applyA2UIMessage(created, {
      updateComponents: {
        surfaceId: 'order',
        components: [{
          id: 'card',
          component: 'Card',
          props: {
            children: [
              { id: 'product', component: 'Input', props: { label: 'Tên sản phẩm', path: '/product' } },
              { id: 'submit', component: 'Button', props: { text: 'Đặt hàng' } },
            ],
          },
        }],
      },
    })

    expect(Object.keys(updated.order.components)).toEqual(['card', 'product', 'submit'])
    expect(updated.order.components.card.children).toEqual(['product', 'submit'])
    expect(updated.order.components.submit.label).toBe('Đặt hàng')
  })

  it('normalizes streaming content', () => {
    expect(contentToText(['Hello ', { text: 'world' }])).toBe('Hello world')
  })
})
