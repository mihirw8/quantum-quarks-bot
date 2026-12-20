"""Thin clients for the free APIs: Gemini (text) and Cloudflare Workers AI (images)."""
import base64
import io
import json
import os
import re
import time

import requests
from PIL import Image

GEMINI_MODEL = os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite"  # light model, biggest free quota
_BASE = "https://generativelanguage.googleapis.com/v1beta"
_model_cache = None


def _version_key(name):
    nums = re.findall(r"\d+(?:\.\d+)?", name)
    return [float(n) for n in nums[:1]] or [0.0]


def candidate_models(key):
    """Only light Flash-Lite models: they have the largest free quota. Pinned model first."""
    return list(dict.fromkeys([GEMINI_MODEL, "gemini-flash-lite-latest"]))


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
    for round_ in range(1):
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
    raise RuntimeError("No Gemini model has free quota left right now")


CF_TEXT_MODELS = [m for m in (os.environ.get("CF_TEXT_MODEL") or "").split(",") if m] or [
    "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
    "@cf/meta/llama-4-scout-17b-16e-instruct",
    "@cf/qwen/qwen3-30b-a3b-fp8",
    "@cf/mistralai/mistral-small-3.1-24b-instruct",
]
_cf_bad = set()


def cf_text(prompt, json_mode=True, temperature=0.7):
    """Writer on the same free Cloudflare account used for images."""
    acct = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    token = os.environ["CLOUDFLARE_API_TOKEN"]
    sys_msg = "You are a precise, expert science writer and fact-checker."
    if json_mode:
        sys_msg += " Reply with one valid JSON object only, no markdown fences, no commentary."
    body = {"messages": [{"role": "system", "content": sys_msg},
                         {"role": "user", "content": prompt}],
            "max_tokens": 3000, "temperature": temperature}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    for model in CF_TEXT_MODELS:
        if model in _cf_bad:
            continue
        url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{model}"
        for attempt in range(2):
            t = time.time()
            try:
                r = requests.post(url, json=body, headers={"Authorization": f"Bearer {token}"},
                                  timeout=150)
            except requests.Timeout:
                print(f"  cloudflare {model}: timed out", flush=True)
                continue
            print(f"  cloudflare {model}: HTTP {r.status_code} in {time.time() - t:.0f}s", flush=True)
            if r.ok:
                out = r.json()["result"]
                out = out.get("response", out) if isinstance(out, dict) else out
                try:
                    if isinstance(out, (dict, list)):
                        return out if json_mode else json.dumps(out)
                    return extract_json(out) if json_mode else out
                except ValueError:
                    print(f"  bad JSON from {model}: {str(out)[:200]!r}", flush=True)
                    continue
            print(f"  {r.text[:300]!r}", flush=True)
            if 400 <= r.status_code < 500 and r.status_code != 429:
                if "response_format" in body and "response_format" in r.text:
                    body.pop("response_format")  # model doesn't support JSON mode: retry without
                    continue
                _cf_bad.add(model)
                break
            time.sleep(10)
    raise RuntimeError("Cloudflare text generation failed on every model")


def write(prompt, json_mode=True, search=False, temperature=0.9):
    """Text generation with provider order from TEXT_PROVIDERS (default: Gemini Flash-Lite, then Cloudflare).

    search=True (Google-grounded fact-check) always tries Gemini first, since only it can search.
    """
    order = (os.environ.get("TEXT_PROVIDERS") or "gemini,cloudflare").split(",")
    if search:
        order = ["gemini"] + [o for o in order if o != "gemini"]
    last = None
    for prov in order:
        try:
            if prov == "gemini" and os.environ.get("GEMINI_API_KEY"):
                return gemini(prompt, json_mode=json_mode, search=search, temperature=temperature)
            if prov == "cloudflare":
                return cf_text(prompt, json_mode=json_mode, temperature=temperature)
        except Exception as e:  # noqa: BLE001
            print(f"{prov} failed: {e}", flush=True)
            last = e
    raise RuntimeError(f"All text providers failed: {last}")


def extract_json(text):
    """Pull the first JSON object out of model text, repairing small syntax slips."""
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M)
    start, end = text.find("{"), text.rfind("}")
    chunk = text[start:end + 1] if start >= 0 else text
    try:
        return json.loads(chunk)
    except ValueError:
        from json_repair import repair_json
        fixed = repair_json(chunk or text, return_objects=True)
        if not isinstance(fixed, dict) or not fixed:
            raise ValueError("no JSON object found")
        return fixed


CF_IMAGE_MODELS = [m for m in (os.environ.get("CF_IMAGE_MODEL") or "").split(",") if m] or [
    "@cf/black-forest-labs/flux-1-schnell",
    "@cf/leonardo/lucid-origin",
    "@cf/leonardo/phoenix-1.0",
    "@cf/bytedance/stable-diffusion-xl-lightning",
    "@cf/stabilityai/stable-diffusion-xl-base-1.0",
]
_img_bad = set()


def _image_bodies(prompt, seed, model):
    """Request bodies to try for a model, most specific first."""
    bodies = []
    if "flux" in model:
        bodies.append({"prompt": prompt, "steps": 8, **({"seed": seed} if seed is not None else {})})
    else:
        bodies.append({"prompt": prompt, "width": 1024, "height": 1280,
                       **({"seed": seed} if seed is not None else {})})
    bodies.append({"prompt": prompt[:1000]})  # minimal fallback
    return bodies


def image(prompt, seed=None):
    """Generate one image with Cloudflare Workers AI, falling back across models. Returns PIL image."""
    acct = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    token = os.environ["CLOUDFLARE_API_TOKEN"]
    for model in CF_IMAGE_MODELS:
        if model in _img_bad:
            continue
        url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{model}"
        for body in _image_bodies(prompt, seed, model):
            for attempt in range(2):
                t = time.time()
                try:
                    r = requests.post(url, json=body, headers={"Authorization": f"Bearer {token}"},
                                      timeout=180)
                except requests.Timeout:
                    print(f"  {model}: timed out", flush=True)
                    continue
                print(f"  {model}: HTTP {r.status_code} in {time.time() - t:.0f}s", flush=True)
                if r.ok:
                    if r.headers.get("content-type", "").startswith("image/"):
                        data = r.content
                    else:
                        data = base64.b64decode(r.json()["result"]["image"])
                    return Image.open(io.BytesIO(data)).convert("RGB")
                print(f"  {r.text[:300]!r}", flush=True)
                if r.status_code == 429 or r.status_code >= 500:
                    time.sleep(10)
                    continue
                break  # 4xx: try next body / model
        _img_bad.add(model)
    raise RuntimeError("Cloudflare image generation failed on every model")
