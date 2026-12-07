"""Does It Mac data-visual style: one place for colors, entity colors and label rules.
Used by chart.py, lines.py, cards.py so every video shares the same look.

Rules
- Surface #0B0D12, text white, secondary text #8A93A6, grid #1C212B.
- Green / yellow / red are STATUS only (best / caution / failed). They never mean "series 3".
- Ranking bars: every bar neutral, the best one green. Identity comes from the text label.
- Lines (several entities on one plot): each app or model has ONE fixed color, the same in every video.
  The five slots pass the colorblind checks on this surface (dataviz validator, dark mode).
- Row label: the thing being compared in bold, the file/quant detail small and muted underneath.
  The model name goes in the subtitle when every row is the same model.
- Numbers are white, never the series color. Every chart: title, one-line subtitle, footer with the machine.
"""
BG, FG, MUTED, GRID = "#0B0D12", "#FFFFFF", "#8A93A6", "#1C212B"
GREEN, YELLOW, RED = "#34D399", "#FBBF24", "#F43F5E"
NEUTRAL = "#56607A"
SLOTS = ["#338CED", "#E76624", "#9887EF", "#D28E05", "#E24D8B"]  # blue, orange, violet, yellow, magenta
APP_COLORS = {"omlx": SLOTS[0], "sushi": SLOTS[1], "mlx_lm": SLOTS[2], "llama.cpp": SLOTS[3], "lm studio": SLOTS[4]}
MODEL_COLORS = {"qwen4": SLOTS[0], "gemma": SLOTS[1], "gpt-oss": SLOTS[2], "inkling": SLOTS[3], "qwen3": SLOTS[4]}
FOOTER = "MacBook Pro M5 Pro · 48 GB · plugged in · chip cooled between runs"

def parts(label):
    """'Model  ·  App  ·  File' -> (model, app, file)"""
    p = [x.strip() for x in label.split("  ·  ")]
    return p[0], (p[1] if len(p) > 1 else ""), " · ".join(p[2:])

def same_model(labels):
    return len({parts(l)[0] for l in labels}) == 1

def row_text(label, by_app):
    """(bold line, muted line) for one row"""
    model, app, file = parts(label)
    return (app or model, file) if by_app else (model, " · ".join(x for x in (app, file) if x))

def entity_color(label, by_app, i=0):
    model, app, _ = parts(label); key = (app if by_app else model).lower()
    table = APP_COLORS if by_app else MODEL_COLORS
    if by_app and "mtp" in label.lower().split("·")[-1] and "lm studio" in key: return "#F0A3C4"  # MTP variant: lighter step of the same hue
    for k, c in table.items():
        if key.startswith(k): return c
    for k, c in table.items():
        if k in key: return c
    return SLOTS[i % len(SLOTS)]

def short_model(label):
    m = parts(label)[0]
    return m.replace("-A3B", "").replace("-", " ")
