#!/usr/bin/env python3
"""Does It Mac style bar charts from results.jsonl (1920x1080 PNG, brand colors).

Run with the Pillow venv:
  ~/.local/share/doesitmac-venv/bin/python chart.py --test short --metric decode_tps --title "Generation speed" --unit "tok/s"
  ... --test "ctx" --ctx 262144 --metric prefill_tps --title "Reading a 256K prompt" --unit "tok/s"
  ... --test short --metric gpu_mem_gb_max --title "GPU memory" --unit GB --lower-better
  ... --code --title "Coding set: problems solved"        (pass rate over all code:* tests)
Bars use the median over runs. --engines limits/orders which engines appear.
--claimed "label=value" adds a grey bar for someone else's published number ("not tested by me").
"""
import argparse, json, os, statistics
from PIL import Image, ImageDraw, ImageFont

import style
from style import BG, FG, MUTED, GRID, GREEN, YELLOW, RED, NEUTRAL
HERE = os.path.dirname(os.path.abspath(__file__))
GREY = "#4B5563"

def font(size, weight="Bold"):
    try:
        f = ImageFont.truetype("/System/Library/Fonts/SFNS.ttf", size)
        try: f.set_variation_by_name(weight)
        except Exception: pass
        return f
    except Exception:
        return ImageFont.truetype("/System/Library/Fonts/HelveticaNeue.ttc", size, index=1)

FAILED = {}

def load(args):
    rows = [json.loads(l) for l in open(os.path.join(HERE, "results.jsonl"))]
    out = {}
    for r in rows:
        if args.engines and r["engine"] not in args.engines: continue
        if args.code:
            if not r["test"].startswith("code"): continue
            out.setdefault(r["label"], []).append(1.0 if r.get("pass") else 0.0)
        else:
            if r["test"] != args.test or (args.ctx and r.get("ctx") != args.ctx): continue
            if args.metric in r and "error" not in r: out.setdefault(r["label"], []).append(r[args.metric])
            elif "error" in r:
                e = r["error"].lower()
                FAILED[r["label"]] = "OUT OF MEMORY" if ("memory" in e or "500" in e or "reset" in e or "refused" in e) else "FAILED"
    if args.code:
        return {k: (100 * sum(v) / len(v), f"{int(sum(v))}/{len(v)}") for k, v in out.items()}
    return {k: (statistics.median(v), len(v)) for k, v in out.items()}

def draw(data, args, prog=None, save=True):
    """prog: list of 0..1 per row (in drawn order) for the reveal animation; None = finished chart"""
    W, H = 1920, 1080
    im = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(im)
    items = sorted(data.items(), key=lambda kv: kv[1][0], reverse=not args.lower_better)
    claimed = []
    for c in args.claimed or []:
        k, v = c.rsplit("=", 1); claimed.append((k, float(v)))
    labels = [k for k, _ in items] + [k for k in FAILED if k not in data]
    by_app = style.same_model(labels) if labels else True
    d.text((90, 70), args.title, font=font(64), fill=FG)
    sub = args.subtitle or ("lower is better" if args.lower_better else "higher is better")
    if by_app and labels and not args.subtitle: sub = f"{style.short_model(labels[0])} · {sub}"
    d.text((92, 150), sub, font=font(30, "Regular"), fill=MUTED)
    top, left, right = 240, 90, W - 260
    n = len(items) + len(claimed) + len([k for k in FAILED if k not in data])
    rowh = min(120, (H - top - 120) // max(n, 1))
    vmax = max([v for _, (v, _) in items] + [v for _, v in claimed] + [1e-9])
    y = top; ri = 0
    def bar(label, v, col, tail):
        nonlocal y, ri
        fr = 1.0 if prog is None else prog[ri]; ri += 1
        name, rest = style.row_text(label, by_app) if "  ·  " in label else (label, "")
        d.text((left, y + 2), name, font=font(38), fill=FG)
        d.text((left, y + 48), rest, font=font(24, "Regular"), fill=MUTED)
        bx = left + 620; bw = int((right - bx) * v / vmax * fr); vv = v * fr
        if fr > 0:
            d.rounded_rectangle((bx, y + 8, bx + max(bw, 6), y + rowh - 30), radius=10, fill=col if fr >= 1 else NEUTRAL)
            val = f"{vv:,.0f}" if v >= 100 else f"{vv:,.1f}"
            d.text((bx + max(bw, 6) + 20, y + 12), f"{val} {args.unit}".strip(), font=font(40), fill=FG)
            if tail and fr >= 1: d.text((bx + max(bw, 6) + 20, y + 58), tail, font=font(22, "Regular"), fill=MUTED)
        y += rowh
    for i, (label, (v, extra)) in enumerate(items):
        tail = f"{extra} solved" if args.code else f"median of {extra}"
        bar(label, v, GREEN if (i == 0 and not args.no_highlight) else NEUTRAL, tail)
    for label, v in claimed:
        bar(label, v, GREY, "published number, not tested by me")
    for label, why in FAILED.items():
        if label in data: continue
        if prog is not None and prog[ri] < 1: ri += 1; y += rowh; continue
        ri += 1
        name, rest = style.row_text(label, by_app)
        d.text((left, y + 2), name, font=font(38), fill=FG)
        d.text((left, y + 48), rest, font=font(24, "Regular"), fill=MUTED)
        d.rounded_rectangle((left + 620, y + 8, left + 640, y + rowh - 30), radius=6, fill=RED)
        d.text((left + 660, y + 12), why, font=font(40), fill=RED)
        y += rowh
    foot = args.footer or style.FOOTER
    d.text((left, H - 70), foot, font=font(24, "Regular"), fill=MUTED)
    d.text((W - 300, H - 70), "DOES IT MAC?", font=font(28), fill=GREEN)
    if not save: return im
    out = args.out or os.path.join(HERE, "charts", f"{(args.title.lower().replace(' ', '-'))[:60]}.png")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    im.save(out); print(out)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", default="short"); ap.add_argument("--ctx", type=int)
    ap.add_argument("--metric", default="decode_tps"); ap.add_argument("--code", action="store_true")
    ap.add_argument("--title", required=True); ap.add_argument("--subtitle"); ap.add_argument("--unit", default="")
    ap.add_argument("--footer"); ap.add_argument("--out")
    ap.add_argument("--engines", type=lambda s: s.split(","))
    ap.add_argument("--lower-better", action="store_true"); ap.add_argument("--no-verdict", action="store_true"); ap.add_argument("--no-highlight", action="store_true")
    ap.add_argument("--claimed", action="append")
    ap.add_argument("--animate", help="write an MP4 where the bars grow one by one, worst first, then hold")
    ap.add_argument("--hold", type=float, default=5.0); ap.add_argument("--grow", type=float, default=1.0); ap.add_argument("--gap", type=float, default=0.5)
    a = ap.parse_args()
    if a.code: a.unit = a.unit or "%"
    data = load(a)
    if a.animate:
        import subprocess
        n = len(data) + len(a.claimed or []) + len([k for k in FAILED if k not in data]); fps = 30
        lead = 1.0; step = a.grow + a.gap; total = lead + n * step + a.hold
        p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "1920x1080", "-r", str(fps), "-i", "-",
                              "-vf", "fps=60", "-c:v", "libx264", "-crf", "16", "-preset", "medium", "-pix_fmt", "yuv420p", "-an", a.animate], stdin=subprocess.PIPE)
        last = None; lastkey = None
        for f in range(int(total * fps)):
            t = f / fps - lead; prog = []
            for i in range(n):
                k = n - 1 - i                      # bottom row (worst) first
                x = min(1.0, max(0.0, (t - k * step) / a.grow)); prog.append(1 - (1 - x) ** 3)
            key = tuple(round(x, 4) for x in prog)
            if key != lastkey: last = draw(data, a, prog, save=False).tobytes(); lastkey = key
            p.stdin.write(last)
        p.stdin.close(); p.wait(); print(a.animate, f"{total:.1f}s")
    else: draw(data, a)
