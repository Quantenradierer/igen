# igen

Private Midjourney web interface (installable PWA, German UI). Midjourney is driven through
Discord by a worker process — see `docs/spec.md`, `docs/adr/0001-*.md`, `docs/protocol/discord-mj.md`
and the glossary in `CONTEXT.md`.

## Development

Backend (Python 3.13, uv):

```bash
cd backend
cp .env.example .env          # fill in MJ_DISCORD_TOKEN, MJ_SERVER_ID, OPENAI_API_KEY – never commit .env
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py runserver 127.0.0.1:8077
uv run python manage.py mj_worker     # separate terminal: the only process talking to Discord
```

Frontend (Vite dev server proxies `/api`, `/media`, `/admin` to the backend):

```bash
cd frontend
npm install
BACKEND_URL=http://127.0.0.1:8077 npx vite --port 5177
```

If you change ports, add the frontend origin to `CSRF_TRUSTED_ORIGINS`.

Users are created in Django admin (`/admin/`); per-user turbo permission and defaults live there too.
Runtime limits (concurrency, timeout) are under *Constance* in admin.

## Tests

```bash
cd backend && uv run pytest       # replays recorded Discord sessions, no network
cd frontend && npx vitest run
```

## Deployment (Docker)

```bash
cp deploy/env.example .env      # fill in secrets, hosts, MJ_DISCORD_TOKEN, MJ_SERVER_ID, OPENAI_API_KEY
docker compose up -d --build
docker compose run --rm web python manage.py createsuperuser
```

Services: `db` (Postgres 17), `web` (gunicorn; runs migrations + collectstatic on start),
`worker` (the single Discord connection — never scale it), `nginx` (PWA, proxy, protected media
via `X-Accel-Redirect`). nginx listens on `IGEN_PORT` (default 8080) without TLS: put your
existing reverse proxy (Caddy/Traefik/nginx) in front, forward `X-Forwarded-Proto`, and let it
handle HTTPS redirect and HSTS. Volumes: `db`, `media` (all images), `static`.

Back up the `db` and `media` volumes together. Update with `git pull && docker compose up -d --build`.
