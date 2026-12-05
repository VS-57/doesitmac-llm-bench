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

HERE = os.path.dirname(os.path.abspath(__file__))
BG, FG, MUTED, GRID = "#0B0D12", "#FFFFFF", "#8A93A6", "#1C212B"
GREEN, YELLOW, RED, GREY = "#34D399", "#FBBF24", "#F43F5E", "#4B5563"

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

def color_for(v, args):
    if args.no_verdict: return GREEN
    if args.metric == "decode_tps" and not args.code:
        return GREEN if v >= 40 else YELLOW if v >= 15 else RED
    return GREEN

def draw(data, args):
    W, H = 1920, 1080
    im = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(im)
    items = sorted(data.items(), key=lambda kv: kv[1][0], reverse=not args.lower_better)
    claimed = []
    for c in args.claimed or []:
        k, v = c.rsplit("=", 1); claimed.append((k, float(v)))
    d.text((90, 70), args.title, font=font(64), fill=FG)
    sub = args.subtitle or ("lower is better" if args.lower_better else "higher is better")
    d.text((92, 150), sub, font=font(30, "Regular"), fill=MUTED)
    top, left, right = 240, 90, W - 260
    n = len(items) + len(claimed) + len([k for k in FAILED if k not in data])
    rowh = min(120, (H - top - 120) // max(n, 1))
    vmax = max([v for _, (v, _) in items] + [v for _, v in claimed] + [1e-9])
    y = top
    def bar(label, v, col, tail):
        nonlocal y
        name, _, rest = label.partition("  ·  ")
        d.text((left, y), name, font=font(34), fill=FG)
        d.text((left, y + 40), rest, font=font(24, "Regular"), fill=MUTED)
        bx = left + 620; bw = int((right - bx) * v / vmax)
        d.rounded_rectangle((bx, y + 8, bx + max(bw, 6), y + rowh - 30), radius=10, fill=col)
        val = f"{v:,.0f}" if v >= 100 else f"{v:,.1f}"
        d.text((bx + max(bw, 6) + 20, y + 12), f"{val} {args.unit}".strip(), font=font(40), fill=FG)
        if tail: d.text((bx + max(bw, 6) + 20, y + 58), tail, font=font(22, "Regular"), fill=MUTED)
        y += rowh
    for label, (v, extra) in items:
        tail = f"{extra} solved" if args.code else f"median of {extra}"
        bar(label, v, color_for(v, args), tail)
    for label, v in claimed:
        bar(label, v, GREY, "published number, not tested by me")
    for label, why in FAILED.items():
        if label in data: continue
        name, _, rest = label.partition("  ·  ")
        d.text((left, y), name, font=font(34), fill=FG)
        d.text((left, y + 40), rest, font=font(24, "Regular"), fill=MUTED)
        d.rounded_rectangle((left + 620, y + 8, left + 640, y + rowh - 30), radius=6, fill=RED)
        d.text((left + 660, y + 12), why, font=font(40), fill=RED)
        y += rowh
    foot = args.footer or "MacBook Pro M5 Pro · 48 GB · plugged in · chip cooled between runs"
    d.text((left, H - 70), foot, font=font(24, "Regular"), fill=MUTED)
    d.text((W - 300, H - 70), "DOES IT MAC?", font=font(28), fill=GREEN)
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
    ap.add_argument("--lower-better", action="store_true"); ap.add_argument("--no-verdict", action="store_true")
    ap.add_argument("--claimed", action="append")
    a = ap.parse_args()
    if a.code: a.unit = a.unit or "%"
    draw(load(a), a)
