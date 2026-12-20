"""Read-only check that every key works. Posts nothing."""
import os
import sys

import requests

ok = True


def report(name, good, detail):
    global ok
    ok &= good
    print(f"{'OK  ' if good else 'FAIL'} {name}: {detail}")


# Instagram
host = os.environ.get("IG_GRAPH_HOST", "graph.instagram.com")
ver = os.environ.get("IG_API_VERSION", "v27.0")
tok, ig = os.environ.get("IG_ACCESS_TOKEN"), os.environ.get("IG_USER_ID")
try:
    r = requests.get(f"https://{host}/{ver}/{ig}", params={
        "fields": "username,account_type,media_count", "access_token": tok}, timeout=30)
    report("Instagram account", r.ok, r.json() if r.ok else r.text[:300])
    r = requests.get(f"https://{host}/{ver}/{ig}/content_publishing_limit", params={
        "fields": "quota_usage,config", "access_token": tok}, timeout=30)
    report("Instagram publish permission", r.ok, r.json() if r.ok else r.text[:300])
except Exception as e:  # noqa: BLE001
    report("Instagram", False, e)

# Gemini
try:
    model = os.environ.get("GEMINI_MODEL") or "gemini-2.5-flash"
    r = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": os.environ.get("GEMINI_API_KEY", "")},
        json={"contents": [{"parts": [{"text": "Say OK"}]}]}, timeout=60)
    report(f"Gemini ({model})", r.ok, "responds" if r.ok else r.text[:300])
except Exception as e:  # noqa: BLE001
    report("Gemini", False, e)

# Cloudflare
try:
    acct = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")
    r = requests.get(f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/models/search",
                     params={"per_page": 1},
                     headers={"Authorization": f"Bearer {os.environ.get('CLOUDFLARE_API_TOKEN', '')}"},
                     timeout=30)
    report("Cloudflare Workers AI", r.ok, "token and account id work" if r.ok else r.text[:300])
except Exception as e:  # noqa: BLE001
    report("Cloudflare", False, e)

sys.exit(0 if ok else 1)
