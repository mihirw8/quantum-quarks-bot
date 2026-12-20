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
tok0 = os.environ.get("IG_ACCESS_TOKEN", "").strip().strip('"').strip("'").replace(" ", "")
host = os.environ.get("IG_GRAPH_HOST") or ("graph.facebook.com" if tok0.startswith("EAA")
                                           else "graph.instagram.com")
print(f"Instagram host {host}; token starts {tok0[:3]}..., length {len(tok0)}")
ver = os.environ.get("IG_API_VERSION", "v27.0")
tok, ig = tok0, os.environ.get("IG_USER_ID", "").strip()
try:
    r = requests.get(f"https://{host}/{ver}/{ig}", params={
        "fields": "username,account_type,media_count", "access_token": tok}, timeout=30)
    report("Instagram account", r.ok, r.json() if r.ok else r.text[:300])
    r = requests.get(f"https://{host}/{ver}/{ig}/content_publishing_limit", params={
        "fields": "quota_usage,config", "access_token": tok}, timeout=30)
    report("Instagram publish permission", r.ok, r.json() if r.ok else r.text[:300])
except Exception as e:  # noqa: BLE001
    report("Instagram", False, e)

# Text models
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ai  # noqa: E402
try:
    ai.cf_text("Say OK", json_mode=False)
    report("Cloudflare text (main writer)", True, "responds")
except Exception as e:  # noqa: BLE001
    report("Cloudflare text (main writer)", False, e)
try:
    ai.gemini("Say OK", json_mode=False)
    print(f"OK   Gemini (fact-check with Google Search): model {ai._model_cache}")
except Exception as e:  # noqa: BLE001
    print(f"WARN Gemini unavailable, Cloudflare will fact-check instead: {e}")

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
