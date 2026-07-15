import { useState } from 'react'
import { KeyRound, ShieldCheck } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { useAuthStore } from '@/store/auth'
import { Button, Card, Input } from '@/components/ui'

export function UnlockPage() {
  const [key, setKey] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const setAdminKey = useAuthStore((state) => state.setAdminKey)

  const unlock = async () => {
    setLoading(true)
    setError('')
    try {
      const normalized = key.trim()
      await api.verifyAdminKey(normalized)
      setAdminKey(normalized)
    } catch (exception) {
      setError(exception instanceof ApiError ? exception.message : 'Không thể kết nối backend')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="unlock-page">
      <Card className="unlock-card">
        <div className="unlock-icon"><ShieldCheck size={30} /></div>
        <h1>Agent Platform Console</h1>
        <p>Nhập khóa quản trị được cấu hình trong biến môi trường <code>ADMIN_API_KEY</code>.</p>
        <div className="unlock-input">
          <KeyRound size={18} />
          <Input
            type="password"
            autoFocus
            value={key}
            placeholder="X-Admin-Key"
            onChange={(event) => setKey(event.target.value)}
            onKeyDown={(event) => event.key === 'Enter' && void unlock()}
          />
        </div>
        {error ? <div className="alert alert-danger">{error}</div> : null}
        <Button disabled={!key.trim() || loading} onClick={() => void unlock()}>
          {loading ? 'Đang xác thực…' : 'Mở console'}
        </Button>
      </Card>
    </div>
  )
}
