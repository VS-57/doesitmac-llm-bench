#!/usr/bin/env python3
"""Context-size line chart, Does It Mac style: x = context (4K..256K), one line per engine, median per point.
  python3 lines.py --metric ttft_s --title "Waiting time vs document size" --unit s
  python3 lines.py --metric decode_tps --title "Writing speed vs document size" --unit tok/s
  python3 lines.py --metric gpu_mem_gb_max --title "GPU memory vs document size" --unit GB
Use --test depth:50 or followup to plot those tests instead of ctx."""
import argparse, json, math, os, statistics
from PIL import Image, ImageDraw
from chart import font, BG, FG, MUTED, GRID, GREEN, YELLOW, RED, HERE

PALETTE = [GREEN, "#60A5FA", YELLOW, "#C084FC", RED, "#F97316", "#94A3B8"]

def main(a):
    rows = [json.loads(l) for l in open(os.path.join(HERE, "results.jsonl"))]
    series = {}
    for r in rows:
        if r["test"] != a.test or a.metric not in r or "error" in r: continue
        if a.engines and r["engine"] not in a.engines: continue
        series.setdefault(r["label"], {}).setdefault(r["ctx"], []).append(r[a.metric])
    if not series: raise SystemExit("no data")
    pts = {k: sorted((c, statistics.median(v)) for c, v in d.items()) for k, d in series.items()}
    W, H = 1920, 1080
    im = Image.new("RGB", (W, H), BG); g = ImageDraw.Draw(im)
    g.text((90, 70), a.title, font=font(64), fill=FG)
    g.text((92, 150), a.subtitle or "median of runs · log scale on context", font=font(30, "Regular"), fill=MUTED)
    L, R, T, B = 200, W - 600, 250, H - 170
    ctxs = sorted({c for p in pts.values() for c, _ in p})
    vmax = max(v for p in pts.values() for _, v in p) * 1.12
    X = lambda c: L + (math.log2(c) - math.log2(ctxs[0])) / max(1e-9, math.log2(ctxs[-1]) - math.log2(ctxs[0])) * (R - L)
    Y = lambda v: B - v / vmax * (B - T)
    for i in range(6):
        v = vmax * i / 5; g.line((L, Y(v), R, Y(v)), fill=GRID, width=2)
        g.text((L - 120, Y(v) - 16), f"{v:,.0f}" if vmax > 20 else f"{v:.1f}", font=font(26, "Regular"), fill=MUTED)
    for c in ctxs:
        g.text((X(c) - 30, B + 16), f"{c // 1024}K", font=font(28), fill=MUTED)
    g.text((L - 120, T - 50), a.unit, font=font(26, "Regular"), fill=MUTED)
    ly = T
    for i, (label, p) in enumerate(sorted(pts.items())):
        col = PALETTE[i % len(PALETTE)]
        g.line([(X(c), Y(v)) for c, v in p], fill=col, width=6)
        for c, v in p:
            g.ellipse((X(c) - 9, Y(v) - 9, X(c) + 9, Y(v) + 9), fill=col)
        c, v = p[-1]; g.text((X(c) + 16, Y(v) - 20), f"{v:,.0f}" if v >= 100 else f"{v:.1f}", font=font(32), fill=col)
        name, _, rest = label.partition("  ·  ")
        g.rectangle((R + 140, ly + 10, R + 170, ly + 40), fill=col)
        g.text((R + 185, ly), rest or name, font=font(26), fill=FG); ly += 70
    g.text((L, H - 70), "MacBook Pro M5 Pro · 48 GB · plugged in · chip cooled between runs", font=font(24, "Regular"), fill=MUTED)
    g.text((W - 300, H - 70), "DOES IT MAC?", font=font(28), fill=GREEN)
    out = a.out or os.path.join(HERE, "charts", f"lines-{a.test.replace(':', '')}-{a.metric}.png")
    os.makedirs(os.path.dirname(out), exist_ok=True); im.save(out); print(out)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--metric", required=True); ap.add_argument("--title", required=True)
    ap.add_argument("--unit", default=""); ap.add_argument("--subtitle"); ap.add_argument("--test", default="ctx")
    ap.add_argument("--engines", type=lambda s: s.split(",")); ap.add_argument("--out")
    main(ap.parse_args())
