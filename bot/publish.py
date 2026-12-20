"""Publish posts/<date>/ as an Instagram carousel via the official Instagram API.

Images must be reachable at a public URL: IMAGE_BASE_URL/<date>/<n>.jpg
(the GitHub workflow uses raw.githubusercontent.com of this public repo).
"""
import json
import os
import sys
import time

import requests

TOKEN = os.environ.get("IG_ACCESS_TOKEN", "").strip().strip('"').strip("'").replace(" ", "")
# Facebook Login tokens start with "EAA" and only work on graph.facebook.com;
# Instagram Login tokens ("IG...") use graph.instagram.com.
HOST = os.environ.get("IG_GRAPH_HOST") or ("graph.facebook.com" if TOKEN.startswith("EAA")
                                           else "graph.instagram.com")
VERSION = os.environ.get("IG_API_VERSION", "v27.0")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def api(method, path, **params):
    params["access_token"] = TOKEN
    url = f"https://{HOST}/{VERSION}/{path}"
    r = requests.request(method, url, data=params if method == "POST" else None,
                         params=params if method == "GET" else None, timeout=60)
    if not r.ok:
        raise RuntimeError(f"{method} {path} failed: {r.status_code} {r.text[:500]}")
    return r.json()


def wait_ready(container_id, tries=10):
    for _ in range(tries):
        status = api("GET", container_id, fields="status_code")["status_code"]
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"container {container_id} status {status}")
        time.sleep(30)
    raise RuntimeError(f"container {container_id} not ready in time")


def publish(date):
    post_dir = os.path.join(ROOT, "posts", date)
    meta_path = os.path.join(post_dir, "post.json")
    with open(meta_path) as f:
        post = json.load(f)
    if post.get("status") == "published":
        print(f"{date} already published ({post.get('media_id')})")
        return
    ig_id = os.environ["IG_USER_ID"].strip()
    print(f"Using {HOST}; token type {TOKEN[:3]}..., length {len(TOKEN)}", flush=True)
    base = os.environ["IMAGE_BASE_URL"].rstrip("/")
    files = sorted(n for n in os.listdir(post_dir) if n.endswith(".jpg"))

    children = []
    for name in files:
        url = f"{base}/{date}/{name}"
        child = api("POST", f"{ig_id}/media", image_url=url, is_carousel_item="true")["id"]
        children.append(child)
    for c in children:
        wait_ready(c)

    carousel = api("POST", f"{ig_id}/media", media_type="CAROUSEL",
                   children=",".join(children), caption=post["instagram_caption"],
                   is_ai_generated="true")["id"]
    wait_ready(carousel)
    media_id = api("POST", f"{ig_id}/media_publish", creation_id=carousel)["id"]

    post.update({"status": "published", "media_id": media_id})
    with open(meta_path, "w") as f:
        json.dump(post, f, ensure_ascii=False, indent=2)
    print(f"Published {date}: {post['topic']} -> media {media_id}")


if __name__ == "__main__":
    publish(sys.argv[1])
