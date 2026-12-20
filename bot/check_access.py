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
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ai
    ai.gemini("Say OK", json_mode=False)
    report("Gemini", True, f"model {ai._model_cache} responds")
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
