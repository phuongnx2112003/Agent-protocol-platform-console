import { useState } from 'react'
import { LockKeyhole, ShieldCheck } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { useAuthStore } from '@/store/auth'
import { Button, Card, Input } from '@/components/ui'

export function LoginPage() {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const setSession = useAuthStore((state) => state.setSession)

  const login = async () => {
    setLoading(true)
    setError('')
    try {
      const session = await api.login(username.trim(), password)
      setSession(session.access_token, session.expires_in, session.user)
    } catch (exception) {
      if (exception instanceof ApiError) {
        setError(`${exception.message}${exception.requestId ? ` · Request ${exception.requestId}` : ''}`)
      } else {
        setError('Không thể kết nối backend')
      }
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="unlock-page">
      <Card className="unlock-card">
        <div className="unlock-icon"><ShieldCheck size={30} /></div>
        <h1>Agent Platform Console</h1>
        <p>Đăng nhập bằng tài khoản được quản trị trong PostgreSQL hoặc dùng OIDC ở API gateway.</p>
        <div className="unlock-input">
          <LockKeyhole size={18} />
          <Input
            autoFocus
            value={username}
            placeholder="Tên đăng nhập"
            autoComplete="username"
            onChange={(event) => setUsername(event.target.value)}
          />
        </div>
        <div className="unlock-input">
          <LockKeyhole size={18} />
          <Input
            type="password"
            value={password}
            placeholder="Mật khẩu"
            autoComplete="current-password"
            onChange={(event) => setPassword(event.target.value)}
            onKeyDown={(event) => event.key === 'Enter' && void login()}
          />
        </div>
        {error ? <div className="alert alert-danger">{error}</div> : null}
        <Button disabled={!username.trim() || !password || loading} onClick={() => void login()}>
          {loading ? 'Đang xác thực…' : 'Đăng nhập'}
        </Button>
      </Card>
    </div>
  )
}
