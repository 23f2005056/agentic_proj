# Tribunal frontend

React, Vite and TypeScript. It shows recorded runs. It can start a run and retry an agent
only while the backend reports local execution: see "Local execution" in the main README.

```
npm install
npm run dev      # https://localhost:5173, forwards /api to http://127.0.0.1:8000
npm test
npm run build    # type check, then dist/
```

- `VITE_API_BASE_URL` is the backend's address for a build that is served from another
  address, for example `https://api.example.com`. It is public: never put a secret in a
  `VITE_` variable. Unset, requests go to the page's own address.
- `npm run dev` uses a certificate made on this computer, so the browser warns once.
- A build with an `http://` backend address is refused.
- The access code is kept in memory only, so it is entered again after a refresh. The
  address keeps the run.
- Verdicts are never counted or combined.
- The tests use placeholder data, not real results.
