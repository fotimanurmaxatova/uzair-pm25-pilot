"""Inline SVG charts for the dashboard (decision 0015).  No JavaScript, no external library, no network.

Rules followed (data-visualisation method): one hue for magnitude, a second hue only for the held-out/test or
second series, zero baseline on every bar, direct value labels on bars, reference lines for thresholds, a legend
whenever two series appear, the sample size and source in every caption, and a table view for every chart.
Colours come from CSS variables, so light and dark mode need no change here.  Labels are HTML-escaped."""
import math
from html import escape

W, H = 600, 300
ML, MR, MT, MB = 58, 18, 16, 44


def fmt(v):
    return f"{v:,.0f}" if abs(v) >= 1000 else f"{v:.2f}".rstrip("0").rstrip(".")


def nice_ticks(lo, hi, n=5):
    if hi <= lo:
        hi = lo + 1
    raw = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(raw))
    step = min((m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw), default=raw)
    start = math.floor(lo / step) * step
    ticks, v = [], start
    while True:
        ticks.append(round(v, 10))
        if v >= hi - 1e-12:
            break
        v += step
    return ticks


def figure(title, svg, unit, caption, source, head, rows, legend=None, wide=False):
    return {"title": title, "svg": svg, "unit": unit, "caption": caption, "source": source,
            "table": {"head": head, "rows": rows}, "legend": legend or [], "wide": wide}


def _svg(title, body, w=W, h=H):
    return f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{escape(title)}">{body}</svg>'


def _frame(xt, yt, sx, sy, xlabel="", ylabel="", xfmt=None):
    """Light grid, axis lines and tick labels.  xt: [(pos, label)], yt: [values]."""
    g = []
    for v in yt:
        y = sy(v)
        g.append(f'<line x1="{ML}" x2="{W - MR}" y1="{y:.1f}" y2="{y:.1f}" class="gl"/>'
                 f'<text x="{ML - 6}" y="{y + 4:.1f}" text-anchor="end" class="tick">{fmt(v)}</text>')
    for pos, label in xt:
        g.append(f'<text x="{pos:.1f}" y="{H - MB + 16}" text-anchor="middle" class="tick">{escape(str(label))}</text>')
    g.append(f'<line x1="{ML}" x2="{W - MR}" y1="{H - MB}" y2="{H - MB}" class="axis"/>'
             f'<line x1="{ML}" x2="{ML}" y1="{MT}" y2="{H - MB}" class="axis"/>')
    if xlabel:
        g.append(f'<text x="{(ML + W - MR) / 2:.0f}" y="{H - 6}" text-anchor="middle" class="axl">{escape(xlabel)}</text>')
    if ylabel:
        g.append(f'<text transform="translate(13 {(MT + H - MB) / 2:.0f}) rotate(-90)" text-anchor="middle" '
                 f'class="axl">{escape(ylabel)}</text>')
    return "".join(g)


def _ref(y, label, sy):
    return (f'<line x1="{ML}" x2="{W - MR}" y1="{sy(y):.1f}" y2="{sy(y):.1f}" class="thr"/>'
            f'<text x="{ML + 4}" y="{sy(y) - 4:.1f}" class="reflbl">{escape(label)}</text>')


# ---------------------------------------------------------------- bars

def bar(title, items, unit, caption, source, horizontal=True, vmax=None, refs=(), head=None, legend=None):
    """Bars from the zero baseline with a value label on every bar.  items: [(label, value, css_class)]."""
    vmax = vmax or max((v for _, v, _ in items), default=1) * 1.15 or 1
    rows = [[label, f"{v:.2f}" if isinstance(v, float) else str(v)] for label, v, _ in items]
    head = head or ["Category", unit]
    if horizontal:
        w, bh, gap, left = 600, 24, 9, 200
        h = len(items) * (bh + gap) + 16
        body = []
        for r_val, r_lbl in refs:
            x = left + (w - left - 90) * r_val / vmax
            body.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="0" y2="{h}" class="thr"/>'
                        f'<text x="{x + 4:.1f}" y="11" class="reflbl">{escape(r_lbl)}</text>')
        for i, (label, v, cls) in enumerate(items):
            y = 14 + i * (bh + gap)
            bw = max(0.0, (w - left - 90) * v / vmax)
            vtxt = f"{v:.2f}" if isinstance(v, float) else f"{v:g}"
            body.append(f'<text x="{left - 8}" y="{y + 16}" text-anchor="end" class="lbl">{escape(label)}</text>'
                        f'<rect x="{left}" y="{y}" width="{bw:.1f}" height="{bh}" rx="3" class="{cls}"/>'
                        f'<text x="{left + bw + 6:.1f}" y="{y + 16}" class="val">{vtxt}</text>')
        body.append(f'<line x1="{left}" y1="0" x2="{left}" y2="{h}" class="axis"/>')
        return figure(title, _svg(title, "".join(body), w, h), unit, caption, source, head, rows, legend=legend)
    cw, ch, top, bottom = 600, 230, 24, 38
    n = len(items)
    slot = (cw - 24) / n
    bw = min(54, slot * 0.62)
    body = []
    for r_val, r_lbl in refs:
        y = ch - bottom - (ch - top - bottom) * r_val / vmax
        body.append(f'<line x1="12" x2="{cw - 12}" y1="{y:.1f}" y2="{y:.1f}" class="thr"/>'
                    f'<text x="{cw - 14}" y="{y - 4:.1f}" text-anchor="end" class="reflbl">{escape(r_lbl)}</text>')
    for i, (label, v, cls) in enumerate(items):
        bh_ = (ch - top - bottom) * v / vmax
        x = 12 + i * slot + (slot - bw) / 2
        y = ch - bottom - bh_
        body.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{bh_:.1f}" rx="3" class="{cls}"/>'
                    f'<text x="{x + bw / 2:.1f}" y="{y - 5:.1f}" text-anchor="middle" class="val">{v:g}</text>'
                    f'<text x="{x + bw / 2:.1f}" y="{ch - 18}" text-anchor="middle" class="lbl">{escape(label)}</text>')
    body.append(f'<line x1="12" y1="{ch - bottom}" x2="{cw - 12}" y2="{ch - bottom}" class="axis"/>')
    return figure(title, _svg(title, "".join(body), cw, ch), unit, caption, source, head, rows, legend=legend)


def grouped_bar(title, categories, series, unit, caption, source):
    """Vertical grouped bars from zero; series: [(name, css_class, [values per category])] (at most three)."""
    vmax = max(v for _, _, vals in series for v in vals) * 1.15
    cw, ch, top, bottom = 600, 270, 24, 40
    slot = (cw - 24) / len(categories)
    k = len(series)
    bw = min(22, slot * 0.8 / k)
    body = []
    for t in nice_ticks(0, vmax, 4):
        y = ch - bottom - (ch - top - bottom) * t / vmax
        if y >= top - 2:
            body.append(f'<line x1="40" x2="{cw - 8}" y1="{y:.1f}" y2="{y:.1f}" class="gl"/>'
                        f'<text x="34" y="{y + 4:.1f}" text-anchor="end" class="tick">{fmt(t)}</text>')
    for i, cat in enumerate(categories):
        x0 = 40 + i * (cw - 48) / len(categories) + ((cw - 48) / len(categories) - bw * k) / 2
        for j, (_, cls, vals) in enumerate(series):
            h_ = (ch - top - bottom) * vals[i] / vmax
            body.append(f'<rect x="{x0 + j * bw:.1f}" y="{ch - bottom - h_:.1f}" width="{bw - 1:.1f}" height="{h_:.1f}" '
                        f'rx="2" class="{cls}"><title>{escape(cat)}: {vals[i]:.2f}</title></rect>')
        body.append(f'<text x="{x0 + bw * k / 2:.1f}" y="{ch - 22}" text-anchor="middle" class="lbl">{escape(cat)}</text>')
    body.append(f'<line x1="40" x2="{cw - 8}" y1="{ch - bottom}" y2="{ch - bottom}" class="axis"/>')
    rows = [[c] + [f"{vals[i]:.2f}" for _, _, vals in series] for i, c in enumerate(categories)]
    return figure(title, _svg(title, "".join(body), cw, ch), unit, caption, source,
                  ["Category"] + [n for n, _, _ in series], rows, legend=[(c, n) for n, c, _ in series])


# ---------------------------------------------------------------- lines, scatter, histogram

def line(title, series, unit, caption, source, xticks, xlabel, ylabel, refs=(), band=None, ymin=0, ymax=None):
    """series: [(name, css_class, [(x, y)])]; xticks: [(x, label)]; band: (x0, x1, label) shaded region."""
    xs = [x for _, _, pts in series for x, _ in pts]
    ys = [y for _, _, pts in series for _, y in pts]
    x0, x1 = min(xs), max(xs)
    ymax = ymax or max(ys + [r for r, _ in refs]) * 1.1
    yt = nice_ticks(ymin, ymax, 5)
    ymax = max(ymax, yt[-1])

    def sx(x):
        return ML + (W - ML - MR) * (x - x0) / ((x1 - x0) or 1)

    def sy(y):
        return H - MB - (H - MB - MT) * (y - ymin) / (ymax - ymin)
    body = []
    if band:
        b0, b1, blabel = band
        body.append(f'<rect x="{sx(b0):.1f}" y="{MT}" width="{sx(b1) - sx(b0):.1f}" height="{H - MB - MT}" class="band"/>'
                    f'<text x="{(sx(b0) + sx(b1)) / 2:.1f}" y="{MT + 12}" text-anchor="middle" class="reflbl">{escape(blabel)}</text>')
    body.append(_frame([(sx(x), lab) for x, lab in xticks], yt, sx, sy, xlabel, ylabel))
    for r_val, r_lbl in refs:
        body.append(_ref(r_val, r_lbl, sy))
    rows = []
    for name, cls, pts in series:
        d = " ".join(f"{'M' if i == 0 else 'L'}{sx(x):.1f} {sy(y):.1f}" for i, (x, y) in enumerate(pts))
        body.append(f'<path d="{d}" class="ln {cls}"/>')
        for x, y in pts:
            body.append(f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="2.6" class="dot {cls}"/>')
        lx, ly = pts[-1]
        if len(series) > 1:
            body.append(f'<text x="{sx(lx) - 4:.1f}" y="{sy(ly) - 8:.1f}" text-anchor="end" class="lbl">{escape(name)}</text>')
    xlab = dict(xticks)
    for name, _, pts in series:
        rows += [[name, xlab.get(x, fmt(x)), f"{y:.2f}"] for x, y in pts]
    return figure(title, _svg(title, "".join(body)), unit, caption, source, ["Series", "x", unit], rows,
                  legend=[(c, n) for n, c, _ in series] if len(series) > 1 else [])


def scatter(title, series, unit, caption, source, xlabel, ylabel, fit=None, diagonal=False, refs=()):
    """series: [(name, css_class, [(x, y)])]; fit: (slope, label) line through the origin of centred data."""
    xs = [x for _, _, pts in series for x, _ in pts]
    ys = [y for _, _, pts in series for _, y in pts]
    lo_x, hi_x, lo_y, hi_y = min(xs), max(xs), min(ys), max(ys)
    if diagonal:
        lo_x = lo_y = min(lo_x, lo_y)
        hi_x = hi_y = max(hi_x, hi_y)
    xt, yt = nice_ticks(lo_x, hi_x, 5), nice_ticks(lo_y, hi_y, 5)
    lo_x, hi_x, lo_y, hi_y = min(lo_x, xt[0]), max(hi_x, xt[-1]), min(lo_y, yt[0]), max(hi_y, yt[-1])

    def sx(x):
        return ML + (W - ML - MR) * (x - lo_x) / (hi_x - lo_x)

    def sy(y):
        return H - MB - (H - MB - MT) * (y - lo_y) / (hi_y - lo_y)
    body = [_frame([(sx(t), fmt(t)) for t in xt], yt, sx, sy, xlabel, ylabel)]
    for r_val, r_lbl in refs:
        body.append(_ref(r_val, r_lbl, sy))
    if diagonal:
        body.append(f'<line x1="{sx(lo_x):.1f}" y1="{sy(lo_y):.1f}" x2="{sx(hi_x):.1f}" y2="{sy(hi_y):.1f}" class="thr"/>'
                    f'<text x="{sx(hi_x) - 4:.1f}" y="{sy(hi_y) + 14:.1f}" text-anchor="end" class="reflbl">perfect forecast</text>')
    if fit:
        slope, flabel = fit
        x_a, x_b = lo_x, hi_x
        body.append(f'<line x1="{sx(x_a):.1f}" y1="{sy(slope * x_a):.1f}" x2="{sx(x_b):.1f}" y2="{sy(slope * x_b):.1f}" class="fitln"/>'
                    f'<text x="{W - MR - 2}" y="{MT + 12}" text-anchor="end" class="reflbl">{escape(flabel)}</text>')
    rows = []
    for name, cls, pts in series:
        for x, y in pts:
            body.append(f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="3.2" class="pt {cls}"/>')
        rows += [[name, f"{x:.2f}", f"{y:.2f}"] for x, y in pts[:30]]
        if len(pts) > 30:
            rows.append([name, f"… {len(pts)} points in total", ""])
    return figure(title, _svg(title, "".join(body)), unit, caption, source, ["Series", xlabel, ylabel], rows,
                  legend=[(c, n) for n, c, _ in series] if len(series) > 1 else [])


def histogram(title, bins, unit, caption, source, refs=()):
    """bins: [{lo, hi, n}]; reference lines at x values (research thresholds)."""
    top = max(b["n"] for b in bins) * 1.15
    x0, x1 = bins[0]["lo"], bins[-1]["hi"]
    yt = nice_ticks(0, top, 4)

    def sx(x):
        return ML + (W - ML - MR) * (x - x0) / (x1 - x0)

    def sy(y):
        return H - MB - (H - MB - MT) * y / max(top, yt[-1])
    body = [_frame([(sx(b["lo"]), b["lo"]) for b in bins[::2]] + [(sx(x1), x1)], yt, sx, sy, "PM2.5, µg/m³", "rows")]
    for b in bins:
        body.append(f'<rect x="{sx(b["lo"]) + 1:.1f}" y="{sy(b["n"]):.1f}" width="{sx(b["hi"]) - sx(b["lo"]) - 2:.1f}" '
                    f'height="{H - MB - sy(b["n"]):.1f}" class="s1"><title>{b["lo"]}-{b["hi"]}: {b["n"]}</title></rect>')
    for r_val, r_lbl in refs:
        body.append(f'<line x1="{sx(r_val):.1f}" x2="{sx(r_val):.1f}" y1="{MT}" y2="{H - MB}" class="thr"/>'
                    f'<text x="{sx(r_val) + 3:.1f}" y="{MT + 10}" class="reflbl">{escape(r_lbl)}</text>')
    rows = [[f'{b["lo"]}–{b["hi"]}', b["n"]] for b in bins]
    return figure(title, _svg(title, "".join(body)), unit, caption, source, ["PM2.5 bin, µg/m³", "rows"], rows)


# ---------------------------------------------------------------- heatmap, intervals

def heatmap(title, row_labels, col_labels, values, unit, caption, source, vmax):
    """values[r][c]; sequential single hue from the surface to the series colour; the number is printed in each cell."""
    cw, ch, left, top = 600, 40 + 28 * len(row_labels), 96, 30
    cell_w = (cw - left - 8) / len(col_labels)
    body = []
    for c, lab in enumerate(col_labels):
        body.append(f'<text x="{left + c * cell_w + cell_w / 2:.1f}" y="18" text-anchor="middle" class="lbl">{escape(lab)}</text>')
    rows = []
    for r, rl in enumerate(row_labels):
        y = top + r * 28
        body.append(f'<text x="{left - 8}" y="{y + 18}" text-anchor="end" class="lbl">{escape(rl)}</text>')
        for c, v in enumerate(values[r]):
            a = 0.10 + 0.90 * (v / vmax if vmax else 0)
            body.append(f'<rect x="{left + c * cell_w + 1:.1f}" y="{y}" width="{cell_w - 2:.1f}" height="26" rx="3" '
                        f'class="s1" fill-opacity="{a:.2f}"><title>{escape(rl)} {escape(col_labels[c])}: {v}</title></rect>'
                        f'<text x="{left + c * cell_w + cell_w / 2:.1f}" y="{y + 17}" text-anchor="middle" '
                        f'class="{"cellw" if a > 0.55 else "val"}">{v}</text>')
        rows.append([rl] + list(values[r]))
    return figure(title, _svg(title, "".join(body), cw, ch), unit, caption, source, ["City"] + list(col_labels), rows)


def intervals(title, items, unit, caption, source, xlabel, refs=(), per_row_scale=False, wide=True):
    """Estimate with 95% interval per row, zero line always drawn.  items: [(label, est, lo, hi, note)].
    per_row_scale=True gives every row its own x-axis (rows with different units, e.g. Q1-Q4)."""
    n = len(items)
    rh, top = 46, 14
    wv, left, right = 720, 210, 190
    h = top + rh * n + 34
    body, rows = [], []
    lo_all = min([i[2] for i in items] + [0] + [r for r, _ in refs])
    hi_all = max([i[3] for i in items] + [0] + [r for r, _ in refs])
    for k, (label, est, lo, hi, note) in enumerate(items):
        a, b = (min(lo, 0), max(hi, 0)) if per_row_scale else (lo_all, hi_all)
        a, b = a - (b - a) * 0.08 - 1e-9, b + (b - a) * 0.08 + 1e-9

        def sx(x, a=a, b=b):
            return left + (wv - left - right) * (x - a) / (b - a)
        y = top + k * rh + rh / 2
        body.append(f'<text x="{left - 10}" y="{y + 4:.1f}" text-anchor="end" class="lbl">{escape(label)}</text>'
                    f'<line x1="{sx(0):.1f}" x2="{sx(0):.1f}" y1="{y - 16:.1f}" y2="{y + 16:.1f}" class="axis"/>'
                    f'<line x1="{sx(lo):.1f}" x2="{sx(hi):.1f}" y1="{y:.1f}" y2="{y:.1f}" class="ci"/>'
                    f'<line x1="{sx(lo):.1f}" x2="{sx(lo):.1f}" y1="{y - 6:.1f}" y2="{y + 6:.1f}" class="ci"/>'
                    f'<line x1="{sx(hi):.1f}" x2="{sx(hi):.1f}" y1="{y - 6:.1f}" y2="{y + 6:.1f}" class="ci"/>'
                    f'<circle cx="{sx(est):.1f}" cy="{y:.1f}" r="5" class="pt s1"/>'
                    f'<text x="{wv - right + 14}" y="{y + 4:.1f}" class="val">{est:+.2f} [{lo:+.2f}, {hi:+.2f}]</text>')
        if not per_row_scale:
            for r_val, r_lbl in refs:
                body.append(f'<line x1="{sx(r_val):.1f}" x2="{sx(r_val):.1f}" y1="{top}" y2="{top + rh * n}" class="thr"/>'
                            f'<text x="{sx(r_val):.1f}" y="{top + rh * n + 14}" text-anchor="middle" class="reflbl">{escape(r_lbl)}</text>')
        rows.append([label, f"{est:+.3f}", f"{lo:+.3f}", f"{hi:+.3f}", note])
    body.append(f'<text x="{(left + wv - right) / 2:.0f}" y="{h - 6}" text-anchor="middle" class="axl">{escape(xlabel)}</text>')
    return figure(title, _svg(title, "".join(body), wv, h), unit, caption, source,
                  ["Item", "Estimate", "Lower 95%", "Upper 95%", "Note"], rows, wide=wide)


def dots(title, items, unit, caption, source, xlabel, ref, ref_label):
    """Single-value dots on one shared axis with a labelled reference line: items [(label, value)]."""
    vals = [v for _, v in items] + [ref, 0]
    a, b = min(vals), max(vals)
    pad = (b - a) * 0.1 or 1
    a, b = a - pad, b + pad
    rh, top, left = 30, 22, 170
    h = top + rh * len(items) + 36

    def sx(x):
        return left + (W - left - 30) * (x - a) / (b - a)
    body = [f'<line x1="{sx(0):.1f}" x2="{sx(0):.1f}" y1="{top - 6}" y2="{top + rh * len(items)}" class="axis"/>'
            f'<text x="{sx(0):.1f}" y="{top + rh * len(items) + 14}" text-anchor="middle" class="tick">0</text>'
            f'<line x1="{sx(ref):.1f}" x2="{sx(ref):.1f}" y1="{top - 6}" y2="{top + rh * len(items)}" class="thr"/>'
            f'<text x="{sx(ref):.1f}" y="{top + rh * len(items) + 14}" text-anchor="middle" class="reflbl">{escape(ref_label)}</text>']
    for k, (label, v) in enumerate(items):
        y = top + k * rh + rh / 2
        body.append(f'<text x="{left - 10}" y="{y + 4:.1f}" text-anchor="end" class="lbl">{escape(label)}</text>'
                    f'<line x1="{sx(0):.1f}" x2="{sx(v):.1f}" y1="{y:.1f}" y2="{y:.1f}" class="stem"/>'
                    f'<circle cx="{sx(v):.1f}" cy="{y:.1f}" r="5" class="pt s1"/>'
                    f'<text x="{sx(v) + 9:.1f}" y="{y + 4:.1f}" class="val">{v:+.2f}</text>')
    body.append(f'<text x="{(left + W - 30) / 2:.0f}" y="{h - 4}" text-anchor="middle" class="axl">{escape(xlabel)}</text>')
    return figure(title, _svg(title, "".join(body), W, h), unit, caption, source, ["Run", unit],
                  [[l, f"{v:+.3f}"] for l, v in items], wide=True)
