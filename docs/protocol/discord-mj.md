# Discord ↔ Midjourney protocol notes

Captured live on 2026-11-29 in channel `1576637600767418569` (gateway v9, REST v9).
Raw captures (no token inside) live outside the repo until scrubbed into test fixtures.

## Commands

Fetched from `GET /guilds/{guild}/application-command-index` (rate-limited — cache it!).
Use `id` + `version` + the full command object as `data.application_command`.
Relevant: `imagine(prompt)`, `blend(image1, image2, dimensions?, image3..5)`,
`describe(image | link)`, `shorten(prompt)`, `info`, `fast`, `relax`, `turbo`, `settings`,
`prefer`, `show(job_id)`, `list_personalize_codes`.

## Interactions (all `POST /api/v9/interactions`, 204 on accept)

Common: `application_id=936929561302675456`, `guild_id`, `channel_id`, `session_id` (from our
gateway READY), `nonce` (snowflake-shaped, we generate).

| type | use | data |
|---|---|---|
| 2 | slash command | `{version, id, name, type:1, options, application_command, attachments}` |
| 3 | button | `message_id`, `message_flags`, `data: {component_type:2, custom_id}` |
| 5 | modal submit | `data: {id: <modal interaction id>, custom_id, components:[{type:1, components:[{type:4, custom_id, value}]}]}` |

Attachments (for blend/describe): `POST /channels/{id}/attachments {files:[{filename,file_size,id}]}`
→ `upload_url` + `upload_filename`; `PUT` bytes to `upload_url`; then option `{type:11, name, value:<id>}`
and `data.attachments:[{id, filename, uploaded_filename}]`.

Image prompts / `--sref` / `--oref` in `/imagine`: post a normal channel message with the attachment
(`POST /channels/{id}/messages`), use its CDN URL in the prompt. MJ rewrites it to `https://s.mj.run/…`.

## Gateway events we use

- `INTERACTION_CREATE {nonce, id}` → `INTERACTION_SUCCESS {nonce, id}` (or `INTERACTION_FAILURE`).
- `INTERACTION_MODAL_CREATE {nonce, id, custom_id, components}` — sent to *our* session when a button
  opens a dialog. Text input is **prefilled** with the current prompt.
  - Remix: `MJ::RemixModal::<job>::<index>::<n>`, input `MJ::RemixModal::new_prompt`
  - Custom zoom: `MJ::OutpaintCustomZoomModal::<job>`, input `MJ::OutpaintCustomZoomModal::prompt` (value like `prompt --ar 1:1 --zoom 2`)
- `MESSAGE_CREATE` by MJ bot with `interaction_metadata.id == interaction id` → "(Waiting to start)".
  Ephemeral (`flags & 64`) for button/modal jobs, public for slash commands. Carries
  `MJ::CancelJob::ByJobid::<job uuid>`.
- `MESSAGE_UPDATE` same message: content `… (NN%) (fast)`, from ~35 % an attachment preview
  (`…_grid_0.webp`, 512 px, ephemeral CDN). Ends with `(Stopped)` on failure/cancel, or gets deleted.
- Final: new `MESSAGE_CREATE` (flags 0, **no interaction_metadata**), `message_reference` → parent
  message, components contain the job uuid; content links `midjourney.com/jobs/<uuid>`.
  Then the progress message is `MESSAGE_DELETE`d.
- `/describe`, `/shorten`, `/info`: response is a deferred message (`flags` 128/192) updated with an
  **embed** (`description`). Describe buttons: `MJ::Job::PicReader::1..4`, `::all`, `MJ::Picread::Retry`.
  Shorten buttons: `MJ::Job::PromptAnalyzer::1..5`, `MJ::Job::PromptAnalyzerExtended`.

- `/list_personalize_codes`: ephemeral deferred message (flags 192 → 64) whose **plain `content`**
  is the answer (e.g. `No codes found.`), no embed. Recognised via `interaction_metadata.name`.
- `/show <job_id>`: ephemeral "Showing job..." (with interaction_metadata), then a normal result
  message **without** interaction_metadata — exactly like a fresh result with fresh buttons
  (the job uuid stays the same). igen matches it via the open SHOW job's `mj_job_id`.
- `/blend` `dimensions` only accepts the choices `--ar 2:3`, `--ar 1:1`, `--ar 3:2`.
- MJ echoes prompts with its default version appended (`… --ar 3:2 --v 6.1`).

## Status / error embeds (on the job's message, `embeds[0].title` + `description`)

| title | meaning | igen status |
|---|---|---|
| `Job Queued` | account concurrency limit hit, MJ queues it | stays `submitted` ("In MJ-Warteschlange") |
| `Invalid parameter` | e.g. `--zoom` out of 1.0–2.0; arrives as a *separate* ephemeral message | `failed`, show description |
| `Request cancelled due to output filters` | content ends with `(Stopped)`; generated image filtered, no fast time charged | `failed` ("Von Midjourney gefiltert"), retry offered |

Unknown embeds on a job's message → `failed` with the original English text shown.

## Button custom_ids (v6.1)

Grid: `MJ::JOB::upsample::<i>::<job>`, `MJ::JOB::variation::<i>::<job>`, `MJ::JOB::reroll::0::<job>::SOLO`.
Single: `MJ::JOB::upsample_v6r1_2x_subtle|creative::1::<job>::SOLO`, `MJ::JOB::low_variation|high_variation::1::<job>::SOLO`,
`MJ::Inpaint::1::<job>::SOLO` (Vary Region, iframe), `MJ::Outpaint::50|75::1::<job>::SOLO` (zoom 2x/1.5x),
`MJ::Outpaint::100::1::<job>::SOLO` (Make Square, only on non-square images),
`MJ::CustomZoom::<job>`, `MJ::JOB::pan_left|right|up|down::1::<job>::SOLO`, `MJ::JOB::animate_high|low::…` (out of scope).
Version-specific names (e.g. `upsample_v6r1_…`) → never hardcode; render from stored components.

## Files

Grid final: webp 2048² ("full quality"). U-result: png 1024². Upscale subtle/creative: png 2048².

## Vary Region (verified live 2026-11-29)

1. Press `MJ::Inpaint::1::<job>::SOLO` like any button. Our session receives
   `INTERACTION_IFRAME_MODAL_CREATE {nonce, id, custom_id: "MJ::iframe::<code>", iframe_path: "/.proxy/inpaint/index.html"}`
   (only the session that pressed gets it).
2. The editor is a static app at `https://936929561302675456.discordsays.com/.proxy/inpaint/`.
   Its backend is authorised **only by `<code>`** — no cookie or header:
   - `GET  api/get-image-info/<code>` → `{image_url: "./images/<parent job>/<n>_0.webp", prompt}`
   - `POST api/submit-job/<code>` JSON `{mask: <base64, no data: prefix>, prompt}` → 200 JSON;
     4xx JSON `{message}` on errors.
3. Mask: same pixel size as `image_url`, **white = regenerate, black = keep** (the official
   editor sends WebP from a thresholded canvas; igen sends lossless WebP).
4. From there it is an ordinary button job: ephemeral progress message whose
   `interaction_metadata.id` is the button interaction, then a public grid result.

## Unknown

- Cancelling a running job (`MJ::CancelJob::ByJobid::<uuid>`, only on button-job progress messages) — not implemented.
