#!/usr/bin/env python3
"""Vertical short videos (1080x1920, 30 fps, MP4) straight from results.jsonl, Does It Mac style.
Each short = one question, one answer. Silent; add music/sound in the editor if wanted.

  P=~/.local/share/doesitmac-venv/bin/python
  # "Does Qwen4 35B run on Mac?" — big counter rising to the measured tok/s, then the verdict strip
  $P shorts.py verdict --engine sushi-qwen4-stq4 --title "Does Qwen4 35B run on a Mac?"
  # race: bars grow to each engine's value
  $P shorts.py race --metric decode_tps --title "Same AI model. Same Mac. Which app is fastest?" --unit tok/s
  # timer: how long it takes to read a long document (time-lapse)
  $P shorts.py timer --engine sushi-qwen4-stq4 --ctx 262144 --title "How long does a MacBook take to read a whole book?"
"""
import argparse, json, os, statistics, subprocess
from PIL import Image, ImageDraw
from chart import font, BG, FG, MUTED, GRID, GREEN, YELLOW, RED, HERE

W, H, FPS = 1080, 1920, 30
PALETTE = [GREEN, "#60A5FA", YELLOW, "#C084FC", "#F97316", "#94A3B8", RED]

def rows():
    return [json.loads(l) for l in open(os.path.join(HERE, "results.jsonl"))]

def med(rs, key):
    v = [r[key] for r in rs if key in r and "error" not in r]
    return statistics.median(v) if v else None

def ease(t):  # ease-out cubic
    t = max(0.0, min(1.0, t)); return 1 - (1 - t) ** 3

def verdict_for(tps):
    return ("RUNS GREAT", GREEN) if tps >= 40 else ("USABLE", YELLOW) if tps >= 15 else ("TOO SLOW", RED)

def wrap(d, text, f, maxw):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= maxw: cur = t
        else: lines.append(cur); cur = w
    return lines + [cur]

def base(title, sub=None):
    im = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(im)
    f = font(76); y = 170
    for line in wrap(d, title, f, W - 140):
        d.text((70, y), line, font=f, fill=FG); y += 92
    if sub:
        d.text((72, y + 20), sub, font=font(38, "Regular"), fill=MUTED)
    d.rounded_rectangle((70, H - 200, 330, H - 130), radius=14, fill="#1C212B")
    d.text((96, H - 190), "M5 PRO · 48GB", font=font(34), fill=FG)
    d.text((W - 370, H - 182), "DOES IT MAC?", font=font(40), fill=GREEN)
    return im, d

class Writer:
    def __init__(self, out):
        os.makedirs(os.path.dirname(out), exist_ok=True)
        self.p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                                   "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "medium", "-crf", "18",
                                   "-movflags", "+faststart", out], stdin=subprocess.PIPE)
        self.out = out
    def frame(self, im, n=1):
        b = im.tobytes()
        for _ in range(n): self.p.stdin.write(b)
    def close(self):
        self.p.stdin.close(); self.p.wait(); print(self.out)

def label_parts(label):
    name, _, rest = label.partition("  ·  ")
    return name, rest.replace("  ·  ", " · ")

# ---------------------------------------------------------------- verdict
def verdict(a):
    rs = [r for r in rows() if r["engine"] == a.engine]
    tps = med([r for r in rs if r["test"] == "short"], "decode_tps")
    mem = med([r for r in rs if r["test"] == "short"], "gpu_mem_gb_max")
    ctxs = sorted({r["ctx"] for r in rs if r["test"] == "ctx" and r.get("needle_found")})
    name, rest = label_parts(rs[0]["label"])
    word, col = verdict_for(tps)
    w = Writer(a.out or os.path.join(HERE, "shorts", f"verdict-{a.engine}.mp4"))
    total = int(FPS * a.seconds)
    for i in range(total):
        t = i / FPS
        im, d = base(a.title, f"{name} · {rest}")
        v = tps * ease((t - 1.0) / 2.5)
        num = f"{v:,.0f}"
        f = font(330); tw = d.textlength(num, font=f)
        d.text(((W - tw) / 2, 760), num, font=f, fill=FG if t < 3.5 else col)
        d.text(((W - d.textlength("TOKENS / SECOND", font=font(54))) / 2, 1110), "TOKENS / SECOND", font=font(54), fill=MUTED)
        if t > 4.0:
            k = ease((t - 4.0) / 0.6)
            lines = [f"{mem:.0f} GB memory"] if mem else []
            if ctxs: lines.append(f"{ctxs[-1] // 1024}K context ✓")
            lines.append("offline · on a laptop")
            for j, line in enumerate(lines):
                d.text((70 + (1 - k) * 60, 1240 + j * 70), line, font=font(48, "Regular"), fill=FG)
        if t > 5.5:
            k = ease((t - 5.5) / 0.5)
            y0 = H - 420
            d.rounded_rectangle((70, y0, 70 + (W - 140) * k, y0 + 150), radius=20, fill=col)
            if k > 0.6:
                tw = d.textlength(word, font=font(84)); d.text(((W - tw) / 2, y0 + 28), word, font=font(84), fill=BG)
        w.frame(im)
    w.close()

# ---------------------------------------------------------------- race
def race(a):
    data = {}
    for r in rows():
        if r["test"] != a.test or (a.ctx and r.get("ctx") != a.ctx) or a.metric not in r or "error" in r: continue
        if a.engines and r["engine"] not in a.engines: continue
        data.setdefault(r["label"], []).append(r[a.metric])
    items = sorted(((k, statistics.median(v)) for k, v in data.items()), key=lambda kv: kv[1], reverse=not a.lower_better)
    if not items: raise SystemExit("no data")
    vmax = max(v for _, v in items)
    w = Writer(a.out or os.path.join(HERE, "shorts", f"race-{a.test}-{a.metric}.mp4"))
    total = int(FPS * a.seconds)
    for i in range(total):
        t = i / FPS
        im, d = base(a.title, a.subtitle)
        y = 620; rowh = min(260, 900 // len(items))
        for j, (label, v) in enumerate(items):
            name, rest = label_parts(label)
            col = PALETTE[j % len(PALETTE)] if not a.mono else GREEN
            k = ease((t - 1.0 - 0.25 * j) / 3.0)
            d.text((70, y), rest or name, font=font(44), fill=FG)
            bw = (W - 140) * (v / vmax) * k
            d.rounded_rectangle((70, y + 64, 70 + max(bw, 8), y + 64 + 100), radius=16, fill=col)
            val = f"{v * k:,.0f}" if v >= 100 else f"{v * k:,.1f}"
            d.text((90, y + 78), f"{val} {a.unit}", font=font(60), fill=BG if bw > 420 else FG)
            y += rowh
        if t > 5.0 and len(items) > 1:
            best, worst = items[0][1], items[-1][1]
            diff = (best / worst - 1) * 100 if not a.lower_better else (worst / best - 1) * 100
            msg = f"{label_parts(items[0][0])[1].split(' · ')[0]} wins by {diff:.0f}%"
            k = ease((t - 5.0) / 0.5)
            d.text((70 + (1 - k) * 80, H - 400), msg, font=font(64), fill=GREEN)
        w.frame(im)
    w.close()

# ---------------------------------------------------------------- timer
def timer(a):
    rs = [r for r in rows() if r["engine"] == a.engine and r["test"] == "ctx" and r.get("ctx") == a.ctx and "error" not in r]
    if not rs: raise SystemExit("no data")
    secs = statistics.median(r["ttft_s"] for r in rs); toks = statistics.median(r["prompt_tokens"] for r in rs)
    found = all(r.get("needle_found") for r in rs)
    words = int(toks * 0.75)
    name, rest = label_parts(rs[0]["label"])
    w = Writer(a.out or os.path.join(HERE, "shorts", f"timer-{a.engine}-{a.ctx}.mp4"))
    total = int(FPS * a.seconds); run = 6.0  # real reading time shown as a 6 s time-lapse
    for i in range(total):
        t = i / FPS
        im, d = base(a.title, f"{name} · {rest}")
        d.text((70, 560), f"{toks:,.0f} tokens ≈ {words:,} words", font=font(50, "Regular"), fill=MUTED)
        p = ease((t - 1.0) / run) if t > 1.0 else 0
        sec = secs * p
        clock = f"{int(sec // 60)}:{int(sec % 60):02d}"
        f = font(300); tw = d.textlength(clock, font=f)
        d.text(((W - tw) / 2, 760), clock, font=f, fill=FG if p < 1 else GREEN)
        d.rounded_rectangle((70, 1140, W - 70, 1190), radius=25, fill=GRID)
        d.rounded_rectangle((70, 1140, 70 + (W - 140) * p, 1190), radius=25, fill=GREEN)
        d.text((70, 1215), f"reading… {p * 100:.0f}%" if p < 1 else "done", font=font(44, "Regular"), fill=MUTED)
        if t > run + 1.5:
            k = ease((t - run - 1.5) / 0.5)
            msg = "Found the hidden code ✓" if found else "Missed the hidden code ✗"
            d.text((70 + (1 - k) * 80, 1330), msg, font=font(62), fill=GREEN if found else RED)
            d.text((70, 1420), "time-lapse · real time shown on the clock", font=font(34, "Regular"), fill=MUTED)
        w.frame(im)
    w.close()

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    v = sp.add_parser("verdict"); v.add_argument("--engine", required=True); v.add_argument("--title", required=True)
    v.add_argument("--seconds", type=float, default=9); v.add_argument("--out")
    r = sp.add_parser("race"); r.add_argument("--metric", default="decode_tps"); r.add_argument("--test", default="short")
    r.add_argument("--ctx", type=int); r.add_argument("--title", required=True); r.add_argument("--subtitle")
    r.add_argument("--unit", default="tok/s"); r.add_argument("--engines", type=lambda s: s.split(","))
    r.add_argument("--lower-better", action="store_true"); r.add_argument("--mono", action="store_true")
    r.add_argument("--seconds", type=float, default=8); r.add_argument("--out")
    t = sp.add_parser("timer"); t.add_argument("--engine", required=True); t.add_argument("--ctx", type=int, default=262144)
    t.add_argument("--title", required=True); t.add_argument("--seconds", type=float, default=10); t.add_argument("--out")
    a = ap.parse_args()
    {"verdict": verdict, "race": race, "timer": timer}[a.cmd](a)
