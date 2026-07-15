import { describe, expect, it } from 'vitest'
import { ApiError } from '@/lib/api'

describe('ApiError', () => {
  it('preserves granular backend error metadata', () => {
    const error = new ApiError(403, {
      error: {
        code: 'AUTH_FORBIDDEN',
        message: 'Permission is required',
        details: { required_permission: 'agents:write' },
        request_id: 'request-123',
      },
    })
    expect(error.status).toBe(403)
    expect(error.code).toBe('AUTH_FORBIDDEN')
    expect(error.requestId).toBe('request-123')
    expect(error.detail).toEqual({ required_permission: 'agents:write' })
  })
})
