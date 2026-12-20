# Quantum Quarks bot

Creates and publishes one "why it works" carousel a day for @quantumquarks, using only free services.

Pipeline (`bot/generate.py`): pick a fresh topic (rotating categories, never repeats) → write hook + 3 slides + caption with Gemini → fact-check with Google Search grounding and fix issues → strict editor score, rewrite if below 8/10 → 5 images with Cloudflare Workers AI (FLUX) → slides rendered in the page's style (`bot/render.py`) → saved in `posts/<date>/`.
`bot/publish.py` posts the carousel through the official Instagram API (marked as AI-generated).

## Setup
Repository → Settings → Secrets and variables → Actions.

Secrets:
- `IG_ACCESS_TOKEN`, `IG_USER_ID` — from your Meta app (Instagram API with Instagram Login)
- `GEMINI_API_KEY` — aistudio.google.com/apikey
- `CLOUDFLARE_API_TOKEN` (Workers AI permission), `CLOUDFLARE_ACCOUNT_ID`

Variables:
- `AUTO_PUBLISH` = `false` while reviewing drafts, `true` for full auto
- optional: `GEMINI_MODEL`, `IG_GRAPH_HOST` (`graph.facebook.com` if your token is from Facebook Login)

Then run **Actions → Check access (posts nothing)**.

## Daily use
- **Daily post** runs at 6:00 PM IST. With `AUTO_PUBLISH=false` it only saves a draft in `posts/<date>/`.
- To post a draft: **Actions → Publish a draft**, enter the date.
- The repo must be public so Instagram can fetch the images.
