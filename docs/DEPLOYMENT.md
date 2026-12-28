# Deploying the public read-only site

A Render Static Site (frontend), a Render Web Service (backend) and a Supabase PostgreSQL database. Visitors can read recorded runs. Nobody can start a run or retry an agent: in production those routes do not exist.

**Status: deployed on 28 December 2026** at <https://the-tribunal-trb-js-001.onrender.com>, the short way. The home page, both versions' model lists and `/api/health` (database "ok") were checked from outside. The rest of step 6, including the limit on wrong codes, has not been checked on Render.

Keep the database password, the full `DATABASE_URL` and the access code out of the repository, the frontend, chats and screenshots.

## The short way

Two tools do most of steps 1 to 5. The sections below explain every setting, and are the way to do it by hand.

1. **Supabase:** create a project (this one is in Ireland, so `render.yaml` uses Frankfurt), enforce SSL and turn the Data API off (step 1, points 1 to 3).
2. **Database:** with the local database running, run this and answer its questions. It needs the session pooler address (Connect, Session pooler) and the database password.

   ```powershell
   docker compose -f compose.local.yaml run --rm publish
   ```

   It creates the tables, copies the newest COMPLETED run of each version, creates the read-only login and writes a file with the two values for Render to your Documents folder. It never changes the local database or a run that is already there.
3. **Render:** New, Blueprint, this repository. `render.yaml` holds every setting except the two secrets that Render asks for: take them from that file.
4. If Render gives a service another address than the one in `render.yaml`, follow step 5. Then do step 6.

The certificate is in the repository, `backend/certs/supabase-root-2021-ca.crt`. It is Supabase's public root certificate, not a secret: it only lets the backend check that it talks to Supabase. So no secret file is needed on Render.

## 1. Supabase

1. Create a project. Choose the region you will also use on Render.
2. **Data API settings:** turn **Automatically expose new tables** off, then **Enable Data API** off. The application does not use this API, and it would be a second way to reach the tables.
3. **Database Settings, SSL Configuration:** turn on **Enforce SSL on incoming connections** and download the server root certificate. Save it outside the repository.
4. **Connect, Session pooler:** copy the connection string, then change it as follows.

```
postgresql+psycopg://postgres.PROJECT_REF:PASSWORD@POOLER_HOST:5432/postgres?sslmode=verify-full&sslrootcert=CERTIFICATE_PATH
```

- The scheme must be `postgresql+psycopg://`. Supabase shows `postgresql://`.
- Percent-encode special characters in the password (`@` is `%40`, `/` is `%2F`, `%` is `%25`).
- **Use the session pooler, port 5432.** The direct connection is IPv6-only without a paid add-on, and Render is IPv4-only. Transaction mode, port 6543, does not keep the session lock that the backend uses at startup.
- `sslmode=require` is not enough: it encrypts, but does not check who is at the other end.

With `ENVIRONMENT=production` the backend, and Alembic, refuse a URL that does not have `sslmode=verify-full`, a readable root certificate file and a port other than 6543. The error names the problem, never the URL.

## 2. Create the tables

Migrations never run automatically, and the backend does not start until they have been applied. Run them once from your computer, from the repository root, with the virtual environment active:

```powershell
$env:ENVIRONMENT = "production"
$env:DATABASE_URL = Read-Host "Database URL"
alembic -c backend\alembic.ini upgrade head
alembic -c backend\alembic.ini current     # expect: 0002 (head)
Remove-Item Env:DATABASE_URL, Env:ENVIRONMENT
```

- In this URL, `CERTIFICATE_PATH` is the file on your computer, with forward slashes: `C:/path/to/supabase-ca.crt`.
- `Read-Host` keeps the URL out of the command history.
- **Check that the URL names the Supabase host before you press Enter.** Never run `downgrade` on this database: it deletes the tables.

The new database has no runs, so the site lists none until `publish` copies them (see The short way).

### Recommended: a login that can only read

The site only reads, so its database login needs nothing else. In the Supabase SQL editor, after the migration:

```sql
CREATE ROLE tribunal_reader LOGIN PASSWORD 'a-long-random-password';
GRANT USAGE ON SCHEMA public TO tribunal_reader;
GRANT SELECT ON case_runs, agent_executions, audit_events TO tribunal_reader;
```

Then use `tribunal_reader.PROJECT_REF` and its password in Render's `DATABASE_URL`.

- If the database ever holds an unfinished run, startup must mark it as interrupted, which this login cannot do, so the backend does not start.
- If row level security is on for these tables, this login sees no rows.

## 3. Backend: Render Web Service

| Setting | Value |
|---|---|
| Repository, branch | `23f2005056/agentic_proj`, `main` |
| Language | Python 3 |
| Root Directory | `backend` |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1 --no-proxy-headers` |
| Health Check Path | `/api/cases/TRB-JS-001` |
| Pre-Deploy Command | empty |
| Auto-Deploy | off |
| Instances | 1 |

| Environment variable | Value |
|---|---|
| `ENVIRONMENT` | `production` |
| `TRIBUNAL_LOCAL_EXECUTION` | `false` |
| `PYTHON_VERSION` | `3.12.10` |
| `LOG_LEVEL` | `INFO` |
| `CORS_ORIGINS` | the frontend's address, for example `https://NAME.onrender.com` |
| `DATABASE_URL` | secret; `CERTIFICATE_PATH` is `certs/supabase-root-2021-ca.crt` |
| `TRIBUNAL_ACCESS_CODE` | secret; at least 20 random characters |

- **Do not set `OPENROUTER_API_KEY`.** Nothing here uses it.
- Do not set `RENDER`: Render sets it to `true`. The backend then refuses to start unless `ENVIRONMENT` is `production`.
- The health check path does not use the database. `/api/health` does, so a slow database could make Render restart the service again and again.
- `--workers 1`: wrong access codes are counted in the memory of one process.
- `--no-proxy-headers`: Render tells uvicorn to believe `X-Forwarded-For` from anyone, and a visitor can write that header.

## 4. Frontend: Render Static Site

| Setting | Value |
|---|---|
| Repository, branch | `23f2005056/agentic_proj`, `main` |
| Root Directory | `frontend` |
| Build Command | `npm ci --include=dev && npm run build` |
| Publish Directory | `dist` |
| Auto-Deploy | off |

| Environment variable | Value |
|---|---|
| `VITE_API_BASE_URL` | the backend's address, for example `https://API-NAME.onrender.com`, without `/api` |
| `NODE_VERSION` | `26.13.1` |

Set nothing else here: every `VITE_` value is public. The address is built into the files, so build again after changing it. No rewrite rules are needed.

Response headers, for the path `/*`:

| Name | Value |
|---|---|
| `Content-Security-Policy` | `default-src 'self'; connect-src 'self' https://API-NAME.onrender.com; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'` |
| `X-Content-Type-Options` | `nosniff` |
| `Referrer-Policy` | `no-referrer` |

## 5. Connect the two (CORS)

Each service needs the other's address, and Render shows it only once the service exists. So create the backend first with the address you expect for the frontend, create the frontend with the backend's real address, then correct `CORS_ORIGINS` and the `Content-Security-Policy` if either address differs.

`CORS_ORIGINS` is the exact origin: `https://`, no path. The backend refuses `http://` in production, and the frontend build refuses an `http://` backend address. Separate several with commas. `*` is refused in production.

## 6. Check the deployment

```powershell
$api = "https://API-NAME.onrender.com"; $site = "https://NAME.onrender.com"
curl.exe -s "$api/api/health"                                          # {"status":"ok","database":"ok"}
"/docs", "/redoc", "/openapi.json", "/api/runs" | % { curl.exe -s -o NUL -w "$_ %{http_code}`n" "$api$_" }   # 404 404 404 401
curl.exe -s -o NUL -w "%{http_code}`n" -X POST "$api/api/cases/TRB-JS-001/run"           # 404
curl.exe -s -o NUL -w "%{http_code}`n" -X POST "$api/api/runs/x/retry/ADV-01"            # 404
curl.exe -si -H "Origin: $site" "$api/api/health" | Select-String "access-control"        # the site's address
curl.exe -si -H "Origin: https://other.example" "$api/api/health" | Select-String "access-control-allow-origin"   # nothing
```

`"database":"ok"` also shows that TLS verification works: the backend cannot connect without it.

**Check the limit on wrong codes.** The first line sends ten wrong codes with a different forged address each time. The second must answer 429. It locks your own address out for 15 minutes:

```powershell
1..10 | % { curl.exe -s -o NUL -w "%{http_code} " -H "X-Tribunal-Access-Code: wrong" -H "X-Forwarded-For: 192.0.2.$_" "$api/api/runs" }
curl.exe -s -o NUL -w "%{http_code}`n" -H "X-Tribunal-Access-Code: wrong" "$api/api/runs"
```

Then enter the right code from another connection, such as a phone on mobile data. If that is refused too, Render is not sending `CF-Connecting-IP`, and all visitors share one count.

In the browser: the notice about AI-generated output is on every page, the access code opens the run list, no Start button is shown, and the developer console has no errors.

## The limit on wrong access codes

Ten wrong codes from one address within 15 minutes, and that address gets HTTP 429 until the oldest is 15 minutes old, even with the right code. Requests with no code are not counted.

- On Render the address is `CF-Connecting-IP`, which its edge sets. This rests on reports from other Render users, not on Render's documentation, which is why step 6 checks it. `X-Forwarded-For` is never used.
- People behind one shared address, such as an office, are counted together.
- A restart clears the counts. Guessing from many addresses is not stopped by this limit, only by a long, random code.

## If the backend does not start

| Message in the log | Cause |
|---|---|
| `ENVIRONMENT must be production on Render` | The variable is missing or wrong |
| `must set sslmode=verify-full` or `sslrootcert ... must be the path` | See step 1; check the certificate path |
| `Startup reconciliation failed` | The database cannot be reached, is paused, has no tables, or its certificate or name could not be verified |

## Limits of this deployment

- On Render's free plan the backend sleeps after 15 minutes without visitors and takes about a minute to wake.
- Supabase can pause a free project after a week with little activity. The backend cannot start while it is paused.
- Everyone with the access code can read every run.
- The accuracy of the agents' output has not been validated. The site says so on every page.
