# igen – Domain Context

Private web interface (PWA) for Midjourney, driven through Discord. Several users share
**one** Midjourney/Discord account. UI is German; code, comments and commits are English.

## Glossary

| Term | Meaning |
|---|---|
| **MJ account** | The Discord user account (with Midjourney subscription) that igen automates – shared with SINner. Token only in `.env`, never committed. |
| **Channel** | igen's own Discord channel (`1576637600767418569`) on the server shared with SINner where all jobs are posted. |
| **Worker** | The long-running process (`manage.py mj_worker`) that owns the Discord gateway connection, sends interactions and ingests results. The only component that talks to Discord. |
| **Job** | One unit of work sent to Midjourney: an `/imagine`, `/blend`, `/describe`, `/shorten`, or an **Action** on an existing image. Has a status lifecycle (see spec). |
| **Action** | A button press on a result message (U1–4, V1–4, Reroll, Upscale, Vary, Zoom, Pan, Vary Region). Always a Job with a `parent` Image. |
| **Remix** | Optional prompt change when performing an Action (Discord modal). The MJ account always has Remix on; an empty remix prompt means "unchanged". |
| **Image** | A stored result: either a **Grid** (2×2, four candidates) or a **Single** (an upscale or other single-image result). Owns the Discord message id + buttons needed for further Actions. |
| **Grid** | 2×2 result of imagine/variation/reroll/zoom/pan. We store the original plus four **Quadrant** previews. |
| **Single** | Result of U1–4 and follow-up actions on it (Upscale, Vary, Zoom, Pan …). |
| **Lineage** | The parent/child tree between Images created by Actions. |
| **Asset** | An input image (upload, gallery pick, or external URL) used as image prompt, `--sref`, `--oref`, `/blend` or `/describe` input. Stored locally; re-uploaded to Discord per Job because Discord CDN URLs expire. |
| **Defaults** | Per-user parameter set applied to every new prompt (version, `--ar`, `--stylize`, mode, translate/improve toggles, suffix …). Replaces Discord's account-wide `/settings` and `/prefer suffix`. |
| **Preset** | Named per-user parameter snippet (equivalent of `/prefer option set`), usable as `--name` in a prompt or picked in the UI. |
| **Final prompt** | The exact string sent to MJ: chosen prompt text + asset URLs + Defaults + Preset expansion + explicit parameters. Shown to the user before submit. |
| **Translate / Improve** | Optional LLM steps that produce a *suggestion* the user accepts or edits. Original, translated and improved text are all stored. |
| **Mode** | `fast` / `relax` / `turbo`, set per Job via prompt parameter. Turbo requires an admin flag per user. |
| **Nonce** | Random id we attach to each Discord interaction to correlate gateway events with our Job. |
