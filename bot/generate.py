"""Create today's Quantum Quarks carousel: topic -> script -> fact-check -> quality gate -> images -> slides.

Writes posts/<date>/{1..5}.jpg and post.json. Does not publish.
"""
import datetime as dt
import json
import os
import sys

import ai
import render as R

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HISTORY = os.path.join(ROOT, "history.json")
MIN_SCORE = float(os.environ.get("MIN_SCORE", "8"))
MAX_ATTEMPTS = int(os.environ.get("MAX_ATTEMPTS", "2"))

CATEGORIES = [
    "everyday technology (phones, Wi-Fi, GPS, microwaves, screens)",
    "the human body and brain",
    "kitchen and food chemistry",
    "quantum and particle physics in real life",
    "space, light and the sky",
    "weather, water and the earth",
    "materials and engineering (why things don't break, float, stick)",
]

STYLE = ("cinematic photorealistic 3D render, dark navy background, glowing cyan and teal light, "
         "volumetric lighting, glowing particles, high detail, sharp focus, no text, no letters, "
         "no words, no watermark")

WRITE_PROMPT = """You write viral Instagram carousels for "Quantum Quarks" (@quantumquarks), a page that takes
something well known and explains the WHY behind it, accurately, in a fun way.

Today's category: {category}
Never repeat any of these past topics: {past}

First brainstorm 6 candidate topics in this category: familiar things people use or see daily whose real
explanation is surprising. Pick the single one with the strongest "wait, WHAT?" hook whose explanation is WELL ESTABLISHED
science (textbook-level, not debated). Skip anything scientists still argue about (e.g. why we yawn,
why we dream, why cats purr). It must be explainable accurately in 3 short slides.

Then write the post. Rules:
- Hook: two short ALL CAPS lines, playful, curiosity-driven (example: "YOUR PHONE USES" / "GHOST POWERS?! 👻📱").
  line1 max 18 characters, line2 max 22 characters incl. emoji.
- Exactly 3 explainer slides following this arc:
  1. "The rule" (what you'd normally expect), 2. the real mechanism (named), 3. "WHY YOU CARE" (real-life payoff).
  Titles start with "1. ", "2. ", "3. " and may end with one emoji. Max 30 characters.
- Each caption: 18-32 words, punchy, plain English, no jargon without explanation.
  Highlight 2-3 key phrases: wrap with [[...]] for cyan or ((...)) for yellow. Never nest them.
- Simplifications are fine, false statements are not. No made-up numbers.
- cta_headline: 2-5 words ALL CAPS + one emoji, like "PHYSICS IN YOUR POCKET 💡".
- instagram_caption: 3-5 short lines expanding the idea, a question to drive comments,
  "Follow @quantumquarks for daily brain melts 🧠", then 12-18 relevant hashtags.
- image_prompts: 5 vivid scene descriptions (no style words, no text in image):
  [0] an expressive real person reacting with shock/curiosity while holding or looking at the subject,
      bright clean white studio background;
  [1]-[3] a dramatic visual of exactly what each explainer slide says;
  [4] a smiling person pointing at the viewer in a futuristic science lab with glowing holograms.

Return JSON only:
{{"topic": str, "hook_line1": str, "hook_line2": str,
  "slides": [{{"title": str, "caption": str}}, x3],
  "cta_headline": str, "instagram_caption": str, "image_prompts": [str x5],
  "key_claims": [str, ...]}}
"""

FACT_PROMPT = """You are a strict science fact-checker AND a tough editor for a top science-explainer
Instagram page. Check every claim in this post using reliable sources. Simplifications for a general
audience are OK; anything false, misleading or overstated is not. Then score the post 1-10 on: hook
(would people stop scrolling?), clarity (would a 14 year old get it?), accuracy, flow
(rule -> mechanism -> payoff), shareability. Be harsh: 8 means genuinely great.

POST:
{post}

Reply with ONLY a JSON object:
{{"accurate": true/false, "issues": ["..."], "corrections": ["exact replacement wording ..."],
  "scores": {{"hook": n, "clarity": n, "accuracy": n, "flow": n, "shareability": n, "overall": n}},
  "fix_notes": "what would make it a 10"}}
"""

REVISE_PROMPT = """Revise this Instagram post JSON to fix these fact-check issues while keeping the same
format, rules, tone, and highlight markup. Issues: {issues}
Suggested corrections: {corrections}

POST JSON:
{post}

Return the full corrected JSON only."""

CRITIC_PROMPT = """You are a tough editor for a top science-explainer Instagram page. Score this carousel
from 1-10 on each: hook (would people stop scrolling?), clarity (would a 14 year old get it?),
accuracy, flow (rule -> mechanism -> payoff), and shareability. Be harsh: 8 means genuinely great.

POST JSON:
{post}

Return JSON only: {{"hook": n, "clarity": n, "accuracy": n, "flow": n, "shareability": n,
"overall": n, "fix_notes": "what would make it a 10"}}"""


def load_history():
    if os.path.exists(HISTORY):
        with open(HISTORY) as f:
            return json.load(f)
    return []


def strip_markup(s):
    return s.replace("[[", "").replace("]]", "").replace("((", "").replace("))", "")


REQUIRED = ["topic", "hook_line1", "hook_line2", "slides", "cta_headline",
            "instagram_caption", "image_prompts"]


def validate(post):
    assert isinstance(post, dict), "not a JSON object"
    missing = [k for k in REQUIRED if k not in post]
    assert not missing, f"missing fields {missing}"
    assert len(post["slides"]) == 3, "need 3 slides"
    assert len(post["image_prompts"]) == 5, "need 5 image prompts"
    for s in post["slides"]:
        assert s["caption"].count("[[") == s["caption"].count("]]")
        assert s["caption"].count("((") == s["caption"].count("))")


def write_valid(prompt, temperature=0.9, tries=3):
    """Ask for a post until the reply has every field in the right shape."""
    for t in range(tries):
        post = ai.write(prompt, temperature=temperature)
        try:
            validate(post)
            return post
        except (AssertionError, KeyError, TypeError) as e:
            print(f"  reply incomplete ({e}), asking again", flush=True)
            prompt += "\n\nYour last reply was invalid: " + str(e) + ". Return the COMPLETE JSON with all fields."
    raise RuntimeError("Model kept returning incomplete posts")


def write_post(category, history):
    past = ", ".join(h["topic"] for h in history[-200:]) or "none yet"
    best, notes = None, ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        prompt = WRITE_PROMPT.format(category=category, past=past)
        if notes:
            prompt += f"\n\nA previous draft scored too low. Editor notes to apply: {notes}"
        print(f"[attempt {attempt}] writing post ...", flush=True)
        post = write_valid(prompt)
        print(f"[attempt {attempt}] fact-checking: {post['topic']}", flush=True)

        fact_prompt = FACT_PROMPT.format(post=json.dumps(post, ensure_ascii=False))
        try:
            check = ai.extract_json(ai.write(fact_prompt, json_mode=False, search=True,
                                              temperature=0.2))
        except Exception as e:  # noqa: BLE001  search grounding unavailable: check without it
            print(f"search fact-check unavailable ({e}), checking without search")
            check = ai.write(fact_prompt, temperature=0.2)
        if not check.get("accurate", False):
            print(f"[attempt {attempt}] fact issues: {check.get('issues')}")
            post = write_valid(REVISE_PROMPT.format(issues=check.get("issues"),
                                                    corrections=check.get("corrections"),
                                                    post=json.dumps(post, ensure_ascii=False)),
                               temperature=0.3)
            print(f"[attempt {attempt}] re-checking the fixed version", flush=True)
            fact_prompt = FACT_PROMPT.format(post=json.dumps(post, ensure_ascii=False))
            check = ai.write(fact_prompt, temperature=0.2)

        score = dict(check.get("scores") or {}, fix_notes=check.get("fix_notes", ""))
        overall = min(float(score.get("overall", 0)), float(score.get("accuracy", 0)))
        print(f"[attempt {attempt}] topic={post['topic']!r} score={score}")
        post["scores"] = score
        if best is None or overall > best[0]:
            best = (overall, post)
        if overall >= MIN_SCORE:
            break
        notes = score.get("fix_notes", "")
    return best


def make_images(post, out_dir, seed):
    os.makedirs(out_dir, exist_ok=True)
    bgs = []
    for i, p in enumerate(post["image_prompts"]):
        if i in (0, 4):  # people shots: photo look instead of the 3D render style
            full = f"{p}, photorealistic portrait photo, cinematic lighting, no text, no letters"
        else:
            full = f"{p}, {STYLE}"
        print(f"image {i + 1}/5 ...", flush=True)
        bgs.append(ai.image(full, seed=seed + i))
    total = 5
    slides = [R.hook_slide(bgs[0], post["hook_line1"], post["hook_line2"], 0, total)]
    for i, s in enumerate(post["slides"], start=1):
        font = R.ANTON if i == 1 else R.MONT
        slides.append(R.content_slide(bgs[i], s["title"], s["caption"], i, total, title_font=font))
    slides.append(R.cta_slide(bgs[4], post["cta_headline"], 4, total))
    paths = []
    for i, im in enumerate(slides, start=1):
        p = os.path.join(out_dir, f"{i}.jpg")
        im.save(p, "JPEG", quality=92)
        paths.append(p)
    return paths


def main():
    today = os.environ.get("POST_DATE") or dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).date().isoformat()
    out_dir = os.path.join(ROOT, "posts", today)
    if os.path.exists(os.path.join(out_dir, "post.json")) and not os.environ.get("FORCE"):
        print(f"{today} already generated, skipping")
        return 0
    history = load_history()
    day_index = dt.date.fromisoformat(today).toordinal()
    category = os.environ.get("CATEGORY") or CATEGORIES[day_index % len(CATEGORIES)]
    score, post = write_post(category, history)
    if score < MIN_SCORE - 1:
        print(f"Best score {score} is too low, not making a post today.")
        return 1
    make_images(post, out_dir, seed=day_index % 100000)
    post.update({"date": today, "category": category, "status": "draft",
                 "best_score": score})
    with open(os.path.join(out_dir, "post.json"), "w") as f:
        json.dump(post, f, ensure_ascii=False, indent=2)
    history.append({"date": today, "topic": post["topic"], "category": category})
    with open(HISTORY, "w") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)
    print(f"Generated {today}: {post['topic']} (score {score})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
