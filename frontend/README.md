# Agent Platform Admin Console

React/TypeScript SPA cho backend Agent Protocol Platform.

## Scripts

```bash
npm run dev
npm run lint
npm test
npm run build
```

## Environment

```env
VITE_API_BASE_URL=http://localhost:8000
```

Để trống `VITE_API_BASE_URL` khi chạy image Nginx trong Docker Compose; Nginx sẽ
proxy request tới service `api`.
