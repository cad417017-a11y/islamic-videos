import glob
import os
import subprocess

import arabic_reshaper
import numpy as np
from bidi.algorithm import get_display
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 30

GOLD = (212, 175, 55)
GOLD_LIGHT = (245, 215, 120)
WHITE = (255, 255, 255)
GRAY = (150, 150, 160)

_RESHAPER = arabic_reshaper.ArabicReshaper(
    configuration={"delete_harakat": False, "delete_tatweel": False, "support_ligatures": True}
)

_FONT_PATTERNS = {
    "quran": ["fonts/AmiriQuran*.ttf", "/usr/share/fonts/**/AmiriQuran*.ttf",
              "/usr/share/fonts/**/Amiri-Regular.ttf"],
    "regular": ["fonts/Amiri-Regular.ttf", "/usr/share/fonts/**/Amiri-Regular.ttf"],
    "bold": ["fonts/Amiri-Bold.ttf", "/usr/share/fonts/**/Amiri-Bold.ttf",
             "/usr/share/fonts/**/Amiri-Regular.ttf"],
}
_FALLBACK = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def load_font(kind, size):
    for pattern in _FONT_PATTERNS[kind]:
        found = sorted(glob.glob(pattern, recursive=True))
        if found:
            return ImageFont.truetype(found[0], size)
    return ImageFont.truetype(_FALLBACK, size)

def ar(text):
    from PIL import features
    if features.check("raqm"):
        return text
    return get_display(_RESHAPER.reshape(text))




def wrap(text, font, max_w):
    lines, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        if cur and font.getlength(ar(trial)) > max_w:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def render_text(text, font, fill, max_w=W - 200, line_gap=1.5, glow=0, glow_color=None):
    lines = wrap(text, font, max_w)
    lh = int(font.size * line_gap)
    pad = glow * 3 + 30
    w = max_w + pad * 2
    h = lh * len(lines) + pad * 2
    fill = tuple(fill)[:3] + (255,)
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for i, line in enumerate(lines):
        d.text((w // 2, pad + lh * i + lh // 2), ar(line), font=font, fill=fill, anchor="mm")
    if glow:
        gc = tuple(glow_color or fill)[:3] + (255,)
        g = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        gd = ImageDraw.Draw(g)
        for i, line in enumerate(lines):
            gd.text((w // 2, pad + lh * i + lh // 2), ar(line), font=font, fill=gc, anchor="mm")
        g = g.filter(ImageFilter.GaussianBlur(glow))
        layer = Image.alpha_composite(Image.alpha_composite(g, g), layer)
    return layer


def paste_center(base, layer, cx, cy, opacity=1.0):
    if opacity <= 0:
        return
    if opacity < 1:
        layer = layer.copy()
        alpha = layer.getchannel("A").point(lambda v: int(v * opacity))
        layer.putalpha(alpha)
    base.paste(layer, (int(cx - layer.width / 2), int(cy - layer.height / 2)), layer)


def vertical_gradient(top, bottom):
    t = np.linspace(0, 1, H)[:, None, None]
    arr = np.array(top, dtype=float) * (1 - t) + np.array(bottom, dtype=float) * t
    arr = np.repeat(arr, W, axis=1).astype(np.uint8)
    return Image.fromarray(arr, "RGB")


def make_vignette(strength=0.6):
    y, x = np.ogrid[:H, :W]
    d = np.sqrt(((x - W / 2) / (W / 2)) ** 2 + ((y - H / 2) / (H / 2)) ** 2) / 1.414
    a = (np.clip(d, 0, 1) ** 2 * strength * 255).astype(np.uint8)
    return Image.fromarray(a, "L")


def apply_vignette(img, mask):
    img.paste((0, 0, 0), (0, 0, W, H), mask)


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ease_out(t):
    t = clamp(t)
    return 1 - (1 - t) ** 3


def ease_in_out(t):
    t = clamp(t)
    return 3 * t * t - 2 * t ** 3


def progress(t, start, dur):
    return clamp((t - start) / dur)


def frame_times(seconds):
    total = int(round(seconds * FPS))
    for i in range(total):
        yield i, i / FPS


class VideoWriter:
    def __init__(self, out_path, audio=None):
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        cmd = ["ffmpeg", "-y", "-loglevel", "error",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-"]
        if audio:
            cmd += ["-i", audio]
        else:
            cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
        cmd += ["-map", "0:v", "-map", "1:a",
                "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                "-r", str(FPS), "-c:a", "aac", "-b:a", "192k",
                "-af", "apad", "-shortest", "-movflags", "+faststart", out_path]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    def write(self, img):
        self.proc.stdin.write(img.convert("RGB").tobytes())

    def close(self):
        self.proc.stdin.close()
        if self.proc.wait() != 0:
            raise RuntimeError("ffmpeg failed")
