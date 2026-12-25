# Tribunal frontend

React, Vite and TypeScript. It reads recorded runs from the backend. It cannot start a run
or retry an agent, because the backend does not serve those routes yet.

```
npm install
npm run dev      # http://localhost:5173, forwards /api to http://127.0.0.1:8000
npm test
npm run build    # type check, then dist/
```

- `VITE_API_BASE_URL` is the backend's address for a build that is served from another
  address, for example `https://api.example.com`. It is public: never put a secret in a
  `VITE_` variable. Unset, requests go to the page's own address.
- The access code is kept in memory only, so it is entered again after a refresh. The
  address keeps the run.
- Verdicts are never counted or combined.
- The tests use placeholder data, not real results.
