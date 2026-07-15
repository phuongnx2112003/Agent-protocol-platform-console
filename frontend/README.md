# Agent Platform Admin Console

React/TypeScript console cho quản trị agent, MCP, A2A remotes, users, audit logs và playground.

## Security model

- Access token chỉ nằm trong Zustand memory.
- Refresh token nằm trong cookie `HttpOnly`; JavaScript không đọc được.
- Khi reload trang, app gọi `/api/v1/auth/refresh` để khôi phục session.
- API wrapper retry đúng một lần sau `401` nếu refresh thành công.
- Route, navigation và destructive actions đều kiểm tra permission.
- Backend vẫn là nguồn xác thực cuối cùng; frontend guard chỉ cải thiện UX.

## Run

```bash
npm ci
npm run dev
```

## Validate

```bash
npm run lint
npm run test
npm run build
```
