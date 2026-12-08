import argparse
import math

from PIL import Image, ImageDraw, ImageFilter

from common import (FPS, GOLD, GOLD_LIGHT, GRAY, H, W, VideoWriter, ar, clamp,
                    ease_out, frame_times, load_font, make_vignette,
                    apply_vignette, paste_center, render_text)

BG = (3, 3, 6)
DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
SMALL_W, SMALL_H = 270, 480
BLOBS = [
    (0.25, 0.30, 0.0, (70, 20, 35)),
    (0.75, 0.25, 1.7, (20, 45, 80)),
    (0.30, 0.70, 3.1, (25, 60, 55)),
    (0.78, 0.75, 4.4, (80, 45, 20)),
    (0.50, 0.50, 5.6, (45, 25, 80)),
]


def background(t):
    img = Image.new("RGB", (SMALL_W, SMALL_H), BG)
    d = ImageDraw.Draw(img)
    for bx, by, ph, col in BLOBS:
        x = (bx + 0.06 * math.sin(t * 0.35 + ph)) * SMALL_W
        y = (by + 0.05 * math.cos(t * 0.28 + ph)) * SMALL_H
        r = 38 + 6 * math.sin(t * 0.5 + ph)
        d.ellipse((x - r, y - r, x + r, y + r), fill=col)
    img = img.filter(ImageFilter.GaussianBlur(16))
    return img.resize((W, H), Image.BICUBIC)


def shade(color, f):
    return tuple(int(c * f) for c in color)


def layout_words(draw, words, font, max_w, cy, colors, line_gap):
    space = font.getlength(ar(" ")) or font.size * 0.3
    widths = [font.getlength(ar(w)) for w in words]
    lines, cur, cur_w = [], [], 0
    for i, w in enumerate(widths):
        add = w if not cur else space + w
        if cur and cur_w + add > max_w:
            lines.append(cur)
            cur, cur_w = [i], w
        else:
            cur.append(i)
            cur_w += add
    if cur:
        lines.append(cur)
    lh = int(font.size * line_gap)
    top = cy - lh * len(lines) / 2
    for li, idxs in enumerate(lines):
        total = sum(widths[i] for i in idxs) + space * (len(idxs) - 1)
        x_right = W / 2 + total / 2
        y = top + lh * li + lh / 2
        for i in idxs:
            x_right -= widths[i]
            draw.text((x_right, y), ar(words[i]), font=font, fill=colors[i], anchor="lm")
            x_right -= space
    return top + lh * len(lines)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--surah", required=True)
    p.add_argument("--ayahs", required=True, help="الآيات مفصولة بالرمز |")
    p.add_argument("--start", type=int, default=1)
    p.add_argument("--sec-per-word", type=float, default=0.9)
    p.add_argument("--reciter", default="مشاري راشد العفاسي")
    p.add_argument("--audio", default="")
    p.add_argument("--out", default="output/quran.mp4")
    a = p.parse_args()

    ayahs = [s.strip() for s in a.ayahs.replace("\n", "|").split("|") if s.strip()]
    if not ayahs:
        raise SystemExit("لا توجد آيات")

    f_title = load_font("bold", 72)
    f_small = load_font("quran", 58)
    f_num = load_font("regular", 40)
    f_rec = load_font("regular", 46)

    fixed = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fixed)
    fd.rectangle((50, 50, W - 50, H - 50), outline=shade(GOLD, 0.6) + (255,), width=3)
    fd.line((W / 2 - 120, 280, W / 2 + 120, 280), fill=shade(GOLD, 0.7) + (255,), width=2)
    fd.text((W / 2, 190), ar("سورة " + a.surah), font=f_title, fill=GOLD + (255,), anchor="mm")
    fd.text((W / 2, H - 200), ar(a.reciter), font=f_rec, fill=shade(GOLD, 0.7) + (255,), anchor="mm")

    vignette = make_vignette(0.55)
    plan, t0 = [], 0.0
    for idx, text in enumerate(ayahs):
        words = text.split()
        dur = len(words) * a.sec_per_word + 1.6
        plan.append((t0, dur, words, a.start + idx))
        t0 += dur
    total = t0 + 0.5

    writer = VideoWriter(a.out, a.audio or None)
    for _, t in frame_times(total):
        img = background(t).convert("RGBA")
        img.alpha_composite(fixed)
        cur = None
        for item in plan:
            if item[0] <= t < item[0] + item[1]:
                cur = item
        if cur:
            start, dur, words, num = cur
            local = t - start
            fade = min(ease_out(local / 0.5), clamp((dur - local) / 0.4))
            n_rev = min(int(local / a.sec_per_word) + 1, len(words))
            cur_i = n_rev - 1
            done = local >= len(words) * a.sec_per_word
            wl = local - cur_i * a.sec_per_word

            size = 190
            big_font = load_font("quran", size)
            while big_font.getlength(ar(words[cur_i])) > W - 220 and size > 70:
                size -= 10
                big_font = load_font("quran", size)
            e = ease_out(wl / 0.3)
            layer = render_text(words[cur_i], big_font, GOLD_LIGHT, glow=14, glow_color=GOLD)
            paste_center(img, layer, W / 2, 800 + 30 * (1 - e), opacity=e * fade)

            colors = []
            for i in range(len(words)):
                if done or i < cur_i:
                    colors.append(shade((235, 235, 235), fade))
                elif i == cur_i:
                    colors.append(shade(GOLD_LIGHT, fade))
                else:
                    colors.append(shade((95, 95, 105), fade))
            d = ImageDraw.Draw(img)
            bottom = layout_words(d, words, f_small, W - 220, 1270, colors, 1.9)
            cy = bottom + 70
            d.ellipse((W / 2 - 36, cy - 36, W / 2 + 36, cy + 36),
                      outline=shade(GOLD, fade * 0.8), width=3)
            d.text((W / 2, cy - 4), str(num).translate(DIGITS), font=f_num,
                   fill=shade(GOLD, fade), anchor="mm")
        rgb = img.convert("RGB")
        apply_vignette(rgb, vignette)
        writer.write(rgb)
    writer.close()


if __name__ == "__main__":
    main()
