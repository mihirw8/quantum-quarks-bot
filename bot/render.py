"""Quantum Quarks slide renderer.

Draws text overlays on top of a background image in the page's style.
Highlight markup inside any text:  [[cyan words]]  and  ((yellow words)).
"""
import os
import re
import unicodedata
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1350
HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.join(HERE, "fonts")
ANTON = os.path.join(FONT_DIR, "Anton.ttf")
MONT = os.path.join(FONT_DIR, "Montserrat-ExtraBold.ttf")
EMOJI_FONT = os.environ.get("EMOJI_FONT", "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf")

WHITE = (255, 255, 255)
CYAN = (34, 230, 245)
YELLOW = (255, 236, 0)
TEAL = (40, 190, 200)
HANDLE = "@quantumquarks"

_emoji_font = None


def _font(path, size):
    return ImageFont.truetype(path, size)


def _is_emoji(ch):
    cp = ord(ch)
    return (
        0x1F000 <= cp <= 0x1FAFF
        or 0x2600 <= cp <= 0x27BF
        or 0x2B00 <= cp <= 0x2BFF
        or cp in (0x200D, 0xFE0F, 0x20E3)
    )


def _emoji_img(seq, size):
    """Render one emoji sequence as an RGBA image of height `size`."""
    global _emoji_font
    if _emoji_font is None:
        _emoji_font = ImageFont.truetype(EMOJI_FONT, 109)
    im = Image.new("RGBA", (160 * max(1, len(seq)), 160), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.text((0, 0), seq, font=_emoji_font, embedded_color=True)
    bbox = im.getbbox()
    if not bbox:
        return None
    im = im.crop(bbox)
    r = size / im.height
    return im.resize((max(1, int(im.width * r)), size), Image.LANCZOS)


def parse(text, base):
    """Split marked-up text into (word, color, is_emoji) tokens; '\n' = forced break."""
    tokens = []
    pattern = re.compile(r"\[\[(.+?)\]\]|\(\((.+?)\)\)|([^\[\(]+|[\[\(])", re.S)
    for m in pattern.finditer(text):
        if m.group(1) is not None:
            seg, col = m.group(1), CYAN
        elif m.group(2) is not None:
            seg, col = m.group(2), YELLOW
        else:
            seg, col = m.group(3), base
        for part in re.split(r"(\n| )", seg):
            if part in ("", " "):
                continue
            if part == "\n":
                tokens.append(("\n", col, False))
                continue
            # separate emoji runs from text runs
            buf, emo = "", ""
            for ch in part:
                if _is_emoji(ch):
                    if buf:
                        tokens.append((buf, col, False)); buf = ""
                    emo += ch
                else:
                    if emo:
                        tokens.append((emo, col, True)); emo = ""
                    buf += ch
            if buf:
                if tokens and tokens[-1][0] != "\n" and re.match(r"^[.,!?;:%)]+$", buf):
                    w, c, e = tokens[-1]
                    if not e:  # glue punctuation onto the previous word
                        tokens.append(("\0" + buf, col, False))
                        buf = ""
                if buf:
                    tokens.append((buf, col, False))
            if emo:
                tokens.append((emo, col, True))
    return tokens


def _tok_width(tok, font, size):
    word, _, emo = tok
    word = word.lstrip("\0")
    if emo:
        im = _emoji_img(word, int(size * 0.9))
        return im.width if im else 0
    return font.getlength(word)


def layout(tokens, font, size, max_w):
    space = font.getlength(" ")
    lines, cur, cur_w = [], [], 0
    for tok in tokens:
        if tok[0] == "\n":
            lines.append(cur); cur, cur_w = [], 0
            continue
        w = _tok_width(tok, font, size)
        add = w + (space if cur and not tok[0].startswith("\0") else 0)
        if cur and cur_w + add > max_w:
            lines.append(cur); cur, cur_w = [tok], w
        else:
            cur.append(tok); cur_w += add
    if cur:
        lines.append(cur)
    return lines


def draw_text_block(img, text, font_path, size, box_w, center_x, top, base=WHITE,
                    stroke=0, line_gap=1.08, shadow=True, align="center"):
    """Draw wrapped, highlighted text. Returns the bottom y."""
    font = _font(font_path, size)
    lines = layout(parse(text, base), font, size, box_w)
    space = font.getlength(" ")
    asc, desc = font.getmetrics()
    lh = int((asc + desc) * line_gap)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    y = top
    for line in lines:
        widths = [_tok_width(t, font, size) for t in line]
        gaps = [0] + [0 if t[0].startswith("\0") else space for t in line[1:]]
        total = sum(widths) + sum(gaps)
        x = center_x - total / 2 if align == "center" else center_x - box_w / 2
        for (word, col, emo), w, g in zip(line, widths, gaps):
            x += g
            word = word.lstrip("\0")
            if emo:
                em = _emoji_img(word, int(size * 0.9))
                if em:
                    layer.alpha_composite(em, (int(x), int(y + (asc - em.height) * 0.75)))
            else:
                d.text((x, y), word, font=font, fill=col,
                       stroke_width=stroke, stroke_fill=(0, 0, 0))
            x += w
        y += lh
    if shadow:
        sh = layer.split()[3].filter(ImageFilter.GaussianBlur(8))
        dark = Image.new("RGBA", img.size, (0, 0, 0, 255))
        dark.putalpha(sh.point(lambda a: int(a * 0.7)))
        img.alpha_composite(dark, (0, 6))
    img.alpha_composite(layer)
    return y


def measure(text, font_path, size, box_w, line_gap=1.08):
    font = _font(font_path, size)
    lines = layout(parse(text, WHITE), font, size, box_w)
    asc, desc = font.getmetrics()
    return len(lines) * int((asc + desc) * line_gap)


def fit_size(text, font_path, box_w, max_h, start, minimum=30, line_gap=1.08):
    size = start
    while size > minimum and measure(text, font_path, size, box_w, line_gap) > max_h:
        size -= 2
    return size


def cover(bg, w=W, h=H):
    bg = bg.convert("RGBA")
    r = max(w / bg.width, h / bg.height)
    bg = bg.resize((int(bg.width * r + 0.5), int(bg.height * r + 0.5)), Image.LANCZOS)
    x, y = (bg.width - w) // 2, (bg.height - h) // 2
    return bg.crop((x, y, x + w, y + h))


def gradient(img, top_frac, bottom_frac, strength=200):
    """Darken bottom (and optionally top) for legibility."""
    g = Image.new("L", (1, H))
    for y in range(H):
        a = 0
        if y > H * (1 - bottom_frac):
            a = max(a, int(strength * (y - H * (1 - bottom_frac)) / (H * bottom_frac)))
        if top_frac and y < H * top_frac:
            a = max(a, int(strength * (1 - y / (H * top_frac))))
        g.putpixel((0, y), a)
    shade = Image.new("RGBA", (W, H), (5, 12, 25, 255))
    shade.putalpha(g.resize((W, H)))
    img.alpha_composite(shade)


def swipe_hint(img):
    draw_text_block(img, "Swipe to see ➡️", MONT, 30, 400, W - 175, H - 72, shadow=True)


def dots(img, index, total):
    d = ImageDraw.Draw(img)
    gap, r = 22, 6
    x0 = W / 2 - gap * (total - 1) / 2
    for i in range(total):
        c = (255, 255, 255, 255) if i == index else (255, 255, 255, 110)
        d.ellipse((x0 + i * gap - r, H - 30 - r, x0 + i * gap + r, H - 30 + r), fill=c)


def hook_slide(bg, line1, line2, index=0, total=5):
    """Slide 1: giant two-line hook, yellow then cyan, at the bottom."""
    img = cover(bg)
    gradient(img, 0, 0.45, 210)
    text = f"(({line1}))\n[[{line2}]]"
    size = fit_size(text, ANTON, W - 90, 380, 150, line_gap=1.0)
    h = measure(text, ANTON, size, W - 90, line_gap=1.0)
    draw_text_block(img, text, ANTON, size, W - 90, W / 2, H - 120 - h,
                    stroke=6, line_gap=1.0)
    swipe_hint(img)
    dots(img, index, total)
    return img.convert("RGB")


def content_slide(bg, title, caption, index, total, title_font=None):
    """Middle slides: numbered title on top, image, rounded caption box at bottom."""
    img = cover(bg)
    gradient(img, 0.22, 0.4, 230)
    tf = title_font or ANTON
    tsize = fit_size(title, tf, W - 100, 200, 96 if tf == ANTON else 70)
    draw_text_block(img, title, tf, tsize, W - 100, W / 2, 55, stroke=0)

    box_w = W - 90
    csize = fit_size(caption, ANTON, box_w - 70, 330, 62, line_gap=1.1)
    ch = measure(caption, ANTON, csize, box_w - 70, line_gap=1.1)
    bx0, by1 = 45, H - 110
    by0 = by1 - ch - 50
    box = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(box).rounded_rectangle((bx0, by0, bx0 + box_w, by1), 34,
                                          fill=(10, 16, 28, 205))
    img.alpha_composite(box)
    draw_text_block(img, caption, ANTON, csize, box_w - 70, W / 2, by0 + 22,
                    line_gap=1.1, shadow=False)
    if index < total - 1:
        swipe_hint(img)
    dots(img, index, total)
    return img.convert("RGB")


def cta_slide(bg, headline, index, total, handle=HANDLE):
    """Last slide: headline on top, save-and-follow line at the bottom."""
    img = cover(bg)
    gradient(img, 0.3, 0.3, 220)
    hs = fit_size(headline, MONT, W - 120, 260, 92, line_gap=1.05)
    draw_text_block(img, headline, MONT, hs, W - 120, W / 2, 60, line_gap=1.05)
    draw_text_block(img, f"Save this post & follow\n[[{handle}]] for daily brain melts!",
                    MONT, 44, W - 100, W / 2, H - 200, line_gap=1.15)
    dots(img, index, total)
    return img.convert("RGB")
