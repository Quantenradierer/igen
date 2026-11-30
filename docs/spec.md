# igen – Specification

See `CONTEXT.md` for terminology and `docs/adr/0001-*.md` for the core architecture decision.

## 1. Goals

- Web interface (installable PWA, mobile-first, German UI) offering the Midjourney Discord
  feature set 1:1, **except `/tune` and video/Animate**.
- Login only; users are created in Django admin. No registration.
- Each user sees only their own Jobs, Images, Assets, Defaults and Presets.

## 2. Tech stack

| Layer | Choice |
|---|---|
| Backend | Python 3.13, Django 6.x, django-ninja, session auth (`django_auth`) + CSRF |
| Worker | `manage.py mj_worker`, asyncio, `websockets`, `httpx`, Django ORM via `sync_to_async` |
| DB | `DATABASE_URL`: Postgres (Docker), SQLite (WAL) locally |
| Images | Pillow, WebP; local media volume (`MEDIA_ROOT`) |
| Runtime config | django-constance (concurrency limits, etc.), editable in admin |
| LLM | Provider via env (`LLM_PROVIDER=openai` default, `OPENAI_API_KEY`) |
| Frontend | React 19 + TypeScript + Vite + `vite-plugin-pwa` + TanStack Query + React Router, Tailwind CSS |
| Tests | pytest (+ recorded Discord payload fixtures), Vitest; manual live integration script |
| Tooling | uv (backend), npm (frontend), monorepo |

Layout:

```
igen/
  backend/
    igen/            # Django project (settings, urls, api root)
    accounts/        # UserSettings (defaults, flags), Preset
    studio/          # Job, Image, Asset; API routers; queue logic
    midjourney/      # Discord/MJ client: gateway, rest, commands, components, correlation, prompt builder
    llm/             # translate / improve
  frontend/
  docs/
```

## 3. Environment

```
DJANGO_SECRET_KEY, DATABASE_URL, MEDIA_ROOT, ALLOWED_HOSTS, CSRF_TRUSTED_ORIGINS
MJ_DISCORD_TOKEN      # user token (same as SINner) – .env only, never committed
MJ_SERVER_ID          # same server as SINner
MJ_CHANNEL_ID         # 1576637600767418569
LLM_PROVIDER, OPENAI_API_KEY, LLM_MODEL
```

Constance (admin): `MJ_MAX_CONCURRENT` (default 3 – Basic plan), `MJ_MAX_CONCURRENT_PER_USER` (default 2),
`MJ_JOB_TIMEOUT_MINUTES` (default 15), `TRASH_RETENTION_DAYS` (30).

## 4. Data model (sketch)

- **UserSettings** (1:1 User): `defaults` (JSON: version/niji, ar, stylize, chaos, weird,
  quality, style_raw, sref+sw, oref+ow, personalize codes, no, tile, exp, mode),
  `suffix`, `translate_default`, `improve_default`, `can_turbo` (admin), job counter (admin view).
- **Preset**: user, `name` (slug, used as `--name`), `params` (raw parameter string).
- **Asset**: user, file (WebP), `source` (upload/gallery/url), origin image FK (nullable), created.
- **Job**: user, `kind` (imagine/blend/describe/shorten/action), `parent` Image (for actions),
  `action_custom_id`, `action_extra` (JSON: zoom factor, mask, …), `remix_prompt`,
  `prompt_original`, `prompt_translated`, `prompt_improved`, `prompt_final`, assets (M2M, ordered),
  `mode`, `status`, `progress` (0–100), `preview_file`, `nonce`, `interaction_id`,
  `discord_message_id`, `error_code`, `error_message` (German), `text_result` (JSON, for
  describe/shorten), timestamps (created/submitted/started/finished).
- **Image**: user, job, `kind` (grid/single), `file` (original, lossless WebP), `thumbnail`
  (q80), `quadrants` (4 × q80 for grids), width/height, `discord_message_id`,
  `components` (raw JSON of buttons), `prompt_final` (copy), `params` (parsed, for filters),
  `favorite`, `deleted_at`.

### Job status lifecycle

```
queued → submitting → submitted (INTERACTION_SUCCESS) → running (progress %) → completed
                   ↘ failed (INTERACTION_FAILURE / MJ error / timeout)
queued → cancelled (by user, only before submit)
awaiting_modal: action needs a modal (remix / custom zoom / vary region) – worker submits it
```

## 5. Worker

- Connects to gateway (identify as user client), stores `session_id` from `READY`, heartbeats,
  resumes/reconnects with backoff.
- On start: fetches application-command index for the guild → caches MJ command ids/versions.
- Loop: claims queued Jobs (`select_for_update(skip_locked)`), respecting
  `MJ_MAX_CONCURRENT` and per-user cap, FIFO.
- Submitting:
  - slash command → `POST /interactions` (type 2) with `nonce`;
  - image inputs → upload via `POST /channels/{id}/attachments` (+ PUT to upload URL) first,
    use resulting attachment / URL;
  - action → `POST /interactions` (type 3) with `message_id`, `custom_id`, `message_flags`;
  - modal (`INTERACTION_MODAL_CREATE` from gateway) → modal submit (type 5) with remix
    prompt / custom zoom value;
  - vary region → iframe modal → editor backend `submit-job/<code>` (see protocol notes).
- Ingesting: `INTERACTION_SUCCESS/FAILURE`, `MESSAGE_CREATE`, `MESSAGE_UPDATE` (progress % and
  preview image), MJ error embeds. Final message → download attachment, convert to WebP
  (lossless original, q80 thumbnail/quadrants), store components, mark completed.
- Timeouts → failed. Unknown MJ messages are logged, not fatal.

## 6. API (`/api`, Ninja)

- `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`, `GET /auth/csrf`
- `GET/PUT /settings` (defaults, suffix, toggles); `GET/POST/PUT/DELETE /presets`
- `POST /prompt/preview` → final prompt + banned-word warnings
- `POST /prompt/translate`, `POST /prompt/improve` → suggestion
- `POST /assets` (upload or `{url}`), `GET /assets`
- `POST /jobs/imagine | /jobs/blend | /jobs/describe | /jobs/shorten`
- `POST /images/{id}/actions` `{custom_id, remix_prompt?, extra?}`
- `GET /jobs?active=true` (polled every 2–3 s while active), `GET /jobs/{id}`, `POST /jobs/{id}/cancel`
- `GET /images` (search prompt, filters: ar, version, date, favorite; pagination),
  `GET /images/{id}` (incl. lineage + available actions with German labels),
  `PATCH /images/{id}` (favorite), `DELETE /images/{id}` (soft), `POST /images/{id}/restore`,
  `GET /images/trash`, `GET /images/{id}/download` (original)
- `GET /info` (last cached MJ `/info` result + igen queue status), `POST /info/refresh`
  (user-triggered only: worker sends `/info`; fast time left is shown only on request,
  no automatic polling, no per-job time measurement, no quotas)

All queries are scoped to `request.user`. Media served through an auth-checked view
(X-Accel-Redirect in production), not public.

## 7. Frontend (German)

**Erstellen** has two modes:
- **Einfach** (default, `/`): a chat with the LLM (`LLM_MODEL`, default gpt-6-luna with
  `LLM_REASONING_EFFORT=none`). It sees only text, never images. It answers in German and
  returns a structured proposal: an English prompt, a German summary, `ar`/`style_raw`/`stylize`/
  `chaos`/`weird`/`no`, 2–4 idea chips and a `create` flag (structured JSON output, no keyword
  matching). When the user wants to see an image ("zeig mir …", "mach mir …", follow-ups like
  "mach ihn blau" / "nochmal, aber nachts", which revise the previous prompt), the LLM sets `create`,
  replies with one short sentence ("Ich erstelle dir …") and the backend immediately starts an imagine
  job from the proposal through the normal create path (user defaults, turbo permission, prompt checks);
  the job is linked to the assistant message, so the chat shows progress and then the grid, also after
  reloading. If the checks refuse it, the reason is appended to the reply and the proposal stays.
  Questions and small talk get a plain answer; a proposal without `create` (the user explicitly wanted
  only a prompt) keeps the "Bild erstellen" button, which turns it into a job
  (at most once per proposal; again only if that job failed or was cancelled). The grid shows "Lieblingsbild groß machen" (U) and "Ähnliche Bilder
  von" (V) buttons inline. Chats are stored per user (`Chat`, `ChatMessage`).
- **Profi** (`/profi`): the full composer described below.

The mode selector offers only Standard/Turbo. Fast is the account's normal speed (Basic plan,
no Relax).

Pages: **Anmelden**, **Profi** (prompt composer: text, image inputs, parameter controls
+ raw text, preset picker, translate/improve suggestion, final prompt preview, mode),
**Galerie** (flat stream, grid on desktop, search/filters/favourites), **Detail** (image,
quadrants, action buttons from components, remix dialog, lineage), **Beschreiben**,
**Mischen** (blend), **Kürzen** (shorten), **Einstellungen** (defaults, presets),
**Papierkorb**, **Info**. Active jobs panel with progress % and preview.
PWA: installable, offline shell only, no push. All UI strings in `src/i18n/de.ts`.

## 8. Phases

1. **Foundation + imagine loop**: scaffold, auth, models, admin, worker (gateway, command
   index, imagine with all params + image prompts/sref/oref, U1–4, V1–4, reroll, remix modal),
   correlation, progress polling, gallery + detail + lineage, defaults + presets,
   translate/improve, banned-word warning, soft delete/trash.
2. **Full button set + commands**: Upscale subtle/creative, Vary subtle/strong, Zoom 2×/1.5×/
   custom, Pan ←→↑↓, `/describe`, `/blend`, `/shorten`, `/info`, mode + turbo permission,
   trash cleanup job, `/show` recovery, `/list_personalize_codes`.
   *Done:* tools page (Mischen/Beschreiben/Kürzen/Importieren), "Buttons erneuern" (`/show` for an
   image), import by job id/link (refused if another user owns that job), personalize codes on the
   info page, hourly trash purge in the worker (`manage.py purge_trash` by hand), empty trash /
   delete forever, late results after a timeout are still stored. Not done: cancelling a *running*
   job (MJ's Cancel button exists only on button-job progress messages).
3. **Vary Region** editor (rectangle, lasso, undo, touch, prompt). *Done:* `RegionEditor`
   (pointer events, works with touch), mask validated server-side (0.5–95 % coverage), worker
   submits via the editor backend (see protocol notes).
4. **Docker** (backend, worker, frontend/nginx, Postgres, media volume). *Done:*
   `docker-compose.yml`, `backend/Dockerfile` (uv, gunicorn), `frontend/Dockerfile` (build → nginx),
   `deploy/env.example`; nginx resolves `web` per request so redeploys don't strand it.
   Smoke-tested with Podman (login, upload, X-Accel media, admin static, SPA, cache headers).

## 8a. Protocol facts (captured 2026-11-29, see `docs/protocol/discord-mj.md`)

- Account is on the **Basic** plan: 200 fast min/month, 3 concurrent jobs, **no relax mode**
  (relax option hidden unless `/info` reports it), turbo possible.
- Extra commands available and in scope: `/show <job_id>` (recover a job), `/list_personalize_codes`.
  Not in scope: `/tune`, `/list_tuners`, `/ask`, `/help`, `/invite`, `/subscribe`, `/stealth` (not on Basic).

## 9. Open items

- Remix is confirmed **on** in the account (captured 2026-11-29).
- Vary Region submission protocol: researched and verified live (no browser capture needed).
