"""Thin clients for the free APIs: Gemini (text) and Cloudflare Workers AI (images)."""
import base64
import io
import json
import os
import time

import requests
from PIL import Image

GEMINI_MODEL = os.environ.get("GEMINI_MODEL") or "gemini-2.5-flash"
CF_IMAGE_MODEL = os.environ.get("CF_IMAGE_MODEL") or "@cf/black-forest-labs/flux-1-schnell"


def gemini(prompt, json_mode=True, search=False, temperature=0.9, retries=4):
    """Call Gemini; returns parsed JSON (json_mode) or text."""
    key = os.environ["GEMINI_API_KEY"]
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature},
    }
    if search:
        # Grounding with Google Search for fact-checking. Can't combine with JSON mode.
        body["tools"] = [{"google_search": {}}]
    elif json_mode:
        body["generationConfig"]["responseMimeType"] = "application/json"
    for attempt in range(retries):
        r = requests.post(url, json=body, headers={"x-goog-api-key": key}, timeout=180)
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(20 * (attempt + 1))
            continue
        r.raise_for_status()
        parts = r.json()["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts).strip()
        if json_mode and not search:
            return json.loads(text)
        return text
    r.raise_for_status()
    raise RuntimeError("Gemini kept failing")


def extract_json(text):
    """Pull the first JSON object out of free text (used after search-grounded calls)."""
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


def image(prompt, seed=None, retries=3):
    """Generate one image with Cloudflare Workers AI. Returns a PIL image."""
    acct = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    token = os.environ["CLOUDFLARE_API_TOKEN"]
    url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{CF_IMAGE_MODEL}"
    body = {"prompt": prompt, "steps": 8}
    if seed is not None:
        body["seed"] = seed
    for attempt in range(retries):
        r = requests.post(url, json=body, headers={"Authorization": f"Bearer {token}"}, timeout=180)
        if r.status_code >= 500 or r.status_code == 429:
            time.sleep(15 * (attempt + 1))
            continue
        r.raise_for_status()
        if r.headers.get("content-type", "").startswith("image/"):
            data = r.content
        else:
            data = base64.b64decode(r.json()["result"]["image"])
        return Image.open(io.BytesIO(data)).convert("RGB")
    r.raise_for_status()
    raise RuntimeError("Cloudflare image generation kept failing")
