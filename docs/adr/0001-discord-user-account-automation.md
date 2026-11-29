# ADR 0001 – Drive Midjourney by automating a Discord user account

**Status:** accepted (2026-11-29)

## Context

Midjourney has no public API. Its full feature set (imagine, buttons, remix, zoom, pan,
vary region, describe, blend, shorten) is reachable through the Discord bot. The SINner
project already automates this with a user token, but only for `/imagine`, with hardcoded
command versions and with `--seed` abused as a correlation key.

## Decision

- igen automates the **same** Discord user account / MJ subscription and server as SINner,
  but uses its **own channel** (`1576637600767418569`). Both listeners filter by channel id.
  A ban affects both projects; accepted.
- The risk (violates Discord + Midjourney ToS, possible ban) is **accepted**: private use, few users.
- A single **Worker** process owns the gateway websocket, the gateway `session_id`, and *all*
  outgoing interactions. The web app never calls Discord directly; it writes Jobs to the DB
  and the Worker picks them up. Browser gets updates by polling the API.
- Command ids/versions are **fetched at runtime** (application-command index of the guild) and
  cached, not hardcoded.
- Correlation uses the interaction **nonce** → `INTERACTION_SUCCESS`/`INTERACTION_FAILURE`
  (interaction id) → first MJ message's `interaction_metadata.id` → MJ **job uuid** (from the
  `MJ::CancelJob::ByJobid::<uuid>` button) → final result message (contains the uuid in its
  buttons and `midjourney.com/jobs/<uuid>` link; it has no interaction_metadata). Verified live. `--seed` stays free for users.
- Action buttons are rendered from the **real components** stored with each result message
  (custom_id passthrough), so the UI mirrors Discord 1:1 and survives MJ adding buttons.
- The MJ client code is **ported** from SINner into igen and rewritten; SINner is untouched.

## Consequences

- No Redis/Celery: DB is the queue (Postgres in Docker, SQLite allowed locally).
- igen owns the concurrency limit (FIFO queue, per-user cap) because MJ's limits are per account.
- Account-wide MJ settings (`/settings`, `/prefer`) are pinned once (Remix on, neutral
  defaults) and per-user behaviour is expressed purely through prompt parameters.
- Discord protocol changes break us; recorded payload fixtures make breakage visible in tests.
- The Discord token is a secret: only in `.env` (git-ignored), never in code, fixtures or commits.
  Recorded fixtures are scrubbed of tokens before they are committed.
