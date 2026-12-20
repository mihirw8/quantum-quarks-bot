"""Thin clients for the free APIs: Gemini (text) and Cloudflare Workers AI (images)."""
import base64
import io
import json
import os
import re
import time

import requests
from PIL import Image

GEMINI_MODEL = os.environ.get("GEMINI_MODEL") or ""  # empty = pick automatically
_BASE = "https://generativelanguage.googleapis.com/v1beta"
_model_cache = None
CF_IMAGE_MODEL = os.environ.get("CF_IMAGE_MODEL") or "@cf/black-forest-labs/flux-1-schnell"


def _version_key(name):
    nums = re.findall(r"\d+(?:\.\d+)?", name)
    return [float(n) for n in nums[:1]] or [0.0]


def candidate_models(key):
    """Models to try, best first: configured one, the stable alias, then newest Flash models."""
    names = []
    if GEMINI_MODEL:
        names.append(GEMINI_MODEL)
    names.append("gemini-flash-latest")
    try:
        r = requests.get(f"{_BASE}/models", params={"pageSize": 200},
                         headers={"x-goog-api-key": key}, timeout=60)
        r.raise_for_status()
        found = []
        for m in r.json().get("models", []):
            n = m["name"].split("/", 1)[1]
            if "generateContent" not in m.get("supportedGenerationMethods", []):
                continue
            if "flash" not in n or re.search(r"image|tts|live|audio|embed|exp", n):
                continue
            found.append(n)
        # newest first; full Flash before Flash-Lite (Lite is the fallback with bigger free quota)
        found.sort(key=lambda n: ("lite" not in n, _version_key(n), "preview" not in n), reverse=True)
        names += found
    except Exception as e:  # noqa: BLE001
        print(f"could not list Gemini models: {e}")
    seen = set()
    return [n for n in names if not (n in seen or seen.add(n))]


def _post(model, body, key):
    t = time.time()
    try:
        r = requests.post(f"{_BASE}/models/{model}:generateContent", json=body,
                          headers={"x-goog-api-key": key}, timeout=90)
    except requests.Timeout:
        print(f"  {model}: timed out after 90s", flush=True)
        raise
    print(f"  {model}: HTTP {r.status_code} in {time.time() - t:.0f}s", flush=True)
    return r


_models = None
_bad = set()


def _model_list(key):
    global _models
    if _models is None:
        _models = candidate_models(key)
        print(f"Gemini candidates: {_models}", flush=True)
    return _models


def gemini(prompt, json_mode=True, search=False, temperature=0.9):
    """Call Gemini; returns parsed JSON (json_mode) or text.

    If a model is retired or out of free quota, fail over to the next candidate model
    instead of waiting. If every model is out, wait a minute once (per-minute limits) and retry.
    """
    global _model_cache
    key = os.environ["GEMINI_API_KEY"]
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature},
    }
    if search:
        # Grounding with Google Search for fact-checking. Can't combine with JSON mode.
        body["tools"] = [{"google_search": {}}]
    elif json_mode:
        body["generationConfig"]["responseMimeType"] = "application/json"
    for round_ in range(2):
        for m in _model_list(key):
            if (m, search) in _bad:
                continue
            try:
                r = _post(m, body, key)
            except requests.Timeout:
                continue
            if r.status_code >= 500:
                time.sleep(10)
                try:
                    r = _post(m, body, key)
                except requests.Timeout:
                    continue
            if not r.ok:
                print(f"  {m} unavailable: {r.text[:300]!r}", flush=True)
                _bad.add((m, search))
                continue
            if _model_cache != m:
                print(f"Using Gemini model: {m}", flush=True)
                _model_cache = m
            parts = r.json()["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts).strip()
            if json_mode and not search:
                return json.loads(text)
            return text
        if round_ == 0:
            print("All Gemini models limited; waiting 65s for per-minute limits to reset", flush=True)
            time.sleep(65)
            _bad.clear()
    raise RuntimeError("No Gemini model has free quota left right now")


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
