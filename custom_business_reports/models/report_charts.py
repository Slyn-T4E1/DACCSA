# -*- coding: utf-8 -*-
"""Gráficas SVG para el PDF del Reporte Semanal de Dirección (Etapa 7).

El PDF se genera con wkhtmltopdf, que no ejecuta bien librerías de gráficas en
JavaScript; por eso las gráficas se dibujan aquí como SVG (texto) y se
insertan en la plantilla QWeb.

19.0.14.0.0: números completos y en negritas sobre barras y puntos, y
combo_chart (barras + líneas, con eje derecho en %) para el costo por partida
y el margen operativo NeoData por semana.
"""
import math

from markupsafe import Markup, escape

PALETTE = ['#2F5BEA', '#E8556F', '#F59E0B', '#10B981', '#8B5CF6', '#06B6D4']


def money(value, decimals=2):
    """$1,234,567.89 (negativos: -$1,234.00)."""
    value = value or 0.0
    text = '{:,.{d}f}'.format(abs(value), d=decimals)
    return ('-$' if value < 0 else '$') + text


def short(value):
    """Monto abreviado: $12.3 M, $450 k."""
    value = value or 0.0
    sign = '-' if value < 0 else ''
    number = abs(value)
    if number >= 1e6:
        return '%s$%s M' % (sign, '{:,.1f}'.format(number / 1e6))
    if number >= 1e4:
        return '%s$%s k' % (sign, '{:,.0f}'.format(number / 1e3))
    return '%s$%s' % (sign, '{:,.0f}'.format(number))


def pct(value, decimals=2):
    return '{:,.{d}f} %'.format((value or 0.0) * 100, d=decimals)


def _label(x, y, text, color='#111827', size=12, anchor='middle'):
    """Número de una barra o un punto (19.0.14.0.0): completo, en negritas y sobre
    un fondo blanco semitransparente para que se lea sobre líneas y barras
    (wkhtmltopdf no dibuja bien los contornos de texto)."""
    width = 0.6 * size * len(text)
    x0 = x - width / 2 if anchor == 'middle' else (x - width if anchor == 'end' else x)
    return ('<rect x="%.1f" y="%.1f" width="%.1f" height="%d" rx="3" fill="#FFFFFF" fill-opacity="0.85"/>'
            '<text x="%.1f" y="%.1f" font-size="%d" font-weight="bold" text-anchor="%s" fill="%s">%s</text>'
            ) % (x0 - 2, y - size + 1, width + 4, size + 3, x, y, size, anchor, color, escape(text))


def _scale(min_value, max_value, ticks=6):
    """Eje con marcas "redondas" (19.0.14.0.0): (mínimo, máximo, paso).
    Incluye el cero; p. ej. -1.2 M a 26 M → -5 M a 30 M de 5 M en 5 M."""
    low, high = min(min_value, 0.0), max(max_value, 0.0)
    if high == low:
        high = low + 1.0
    raw = (high - low) / ticks
    magnitude = 10 ** math.floor(math.log10(raw))
    step = next(m * magnitude for m in (1, 2, 2.5, 5, 10) if m * magnitude >= raw)
    return math.floor(low / step) * step, math.ceil(high / step) * step, step


def _place_labels(labels, obstacles=(), min_y=0, max_y=None):
    """Acomoda los números para que no se encimen entre sí ni con las barras:
    si el lugar choca, prueba 14 px arriba o abajo, 28 px... y se queda con el
    primero libre. labels = [(x, y, texto, color)] o con un quinto elemento
    'up' / 'down' (hacia dónde se mueve primero; por omisión abajo).
    obstacles = [(x0, y0, x1, y1)] (barras) → lista de SVG."""
    placed, out = list(obstacles), []

    def free(box):
        return not any(box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3] for b in placed)

    for x, y, text, color, *direction in labels:
        half = 3.6 * len(text)
        sign = -1 if direction and direction[0] == 'up' else 1
        # Con dirección (barras): primero hacia afuera de la barra hasta 3 renglones
        shifts = (0, 14, 28, 42, -14, -28) if direction else (0, 14, -14, 28, -28, 42, -42, 56)
        best = y
        for shift in shifts:
            candidate = y + sign * shift
            if candidate - 12 < min_y or (max_y is not None and candidate > max_y):
                continue
            if free((x - half, candidate - 12, x + half, candidate + 2)):
                best = candidate
                break
        placed.append((x - half, best - 12, x + half, best + 2))
        out.append(_label(x, best, text, color))
    return out


def _nice_max(value):
    """Máximo "redondo" para el eje."""
    if value <= 0:
        return 1.0
    magnitude = 10 ** (len(str(int(value))) - 1)
    for step in (1, 2, 2.5, 5, 10):
        if step * magnitude >= value:
            return step * magnitude
    return 10 * magnitude


def _axis(min_value, max_value):
    top = _nice_max(max(max_value, 0.0))
    bottom = -_nice_max(-min_value) if min_value < 0 else 0.0
    return bottom, top


def bar_chart(categories, series, width=1180, height=330, value_labels=True):
    """Barras agrupadas. series = [(nombre, color, [valores por categoría])]."""
    left, right, top, bottom = 80, 20, 34, 46
    plot_w, plot_h = width - left - right, height - top - bottom
    values = [v for _name, _color, vals in series for v in vals] or [0.0]
    low, high, step = _scale(min(values), max(values) * 1.08)
    span = (high - low) or 1.0
    ticks = int(round(span / step))

    def y(v):
        return top + plot_h * (high - v) / span

    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
             'font-family="Helvetica, Arial, sans-serif">' % (width, height, width, height)]
    # Leyenda
    x = left
    for name, color, _vals in series:
        parts.append('<rect x="%d" y="6" width="14" height="14" rx="2" fill="%s"/>' % (x, color))
        parts.append('<text x="%d" y="18" font-size="14" fill="#374151">%s</text>' % (x + 20, escape(name)))
        x += 30 + 8 * len(name)
    # Ejes y líneas guía
    for i in range(ticks + 1):
        value = low + step * i
        yy = y(value)
        parts.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" stroke="#E5E7EB"/>' % (left, width - right, yy, yy))
        parts.append('<text x="%d" y="%.1f" font-size="12" fill="#6B7280" text-anchor="end">%s</text>'
                     % (left - 8, yy + 4, escape(short(value))))
    parts.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" stroke="#9CA3AF"/>' % (left, width - right, y(0), y(0)))
    # Barras
    groups = max(len(categories), 1)
    group_w = plot_w / groups
    bar_w = min(60, group_w * 0.8 / max(len(series), 1))
    labels = []
    for gi, label in enumerate(categories):
        gx = left + gi * group_w + (group_w - bar_w * len(series)) / 2
        for si, (_name, color, vals) in enumerate(series):
            value = vals[gi] if gi < len(vals) else 0.0
            y0, y1 = sorted((y(0), y(value)))
            bx = gx + si * bar_w
            parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" rx="2"/>'
                         % (bx + 2, y0, bar_w - 4, max(y1 - y0, 0.5), color))
            if value_labels and value:
                ly = y(value) - 6 if value >= 0 else y(value) + 15
                labels.append((bx + bar_w / 2, ly, money(value, 0), '#111827', 'up' if value >= 0 else 'down'))
        parts.append('<text x="%.1f" y="%d" font-size="13" fill="#374151" text-anchor="middle">%s</text>'
                     % (left + gi * group_w + group_w / 2, height - bottom + 22, escape(label)))
    parts.extend(_place_labels(labels, min_y=top - 6))
    parts.append('</svg>')
    return Markup(''.join(parts))


def line_chart(labels, series, width=1180, height=330):
    """Líneas. series = [(nombre, color, [valores por etiqueta])]."""
    left, right, top, bottom = 80, 30, 34, 46
    plot_w, plot_h = width - left - right, height - top - bottom
    values = [v for _name, _color, vals in series for v in vals] or [0.0]
    low, high, step = _scale(min(values), max(values) * 1.08)
    span = (high - low) or 1.0
    ticks = int(round(span / step))

    def y(v):
        return top + plot_h * (high - v) / span

    def x(i):
        return left + (plot_w * i / (len(labels) - 1) if len(labels) > 1 else plot_w / 2)

    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
             'font-family="Helvetica, Arial, sans-serif">' % (width, height, width, height)]
    lx = left
    for name, color, _vals in series:
        parts.append('<rect x="%d" y="10" width="18" height="4" fill="%s"/>' % (lx, color))
        parts.append('<text x="%d" y="18" font-size="14" fill="#374151">%s</text>' % (lx + 24, escape(name)))
        lx += 36 + 8 * len(name)
    for i in range(ticks + 1):
        value = low + step * i
        yy = y(value)
        parts.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" stroke="#E5E7EB"/>' % (left, width - right, yy, yy))
        parts.append('<text x="%d" y="%.1f" font-size="12" fill="#6B7280" text-anchor="end">%s</text>'
                     % (left - 8, yy + 4, escape(short(value))))
    for i, label in enumerate(labels):
        parts.append('<text x="%.1f" y="%d" font-size="13" fill="#374151" text-anchor="middle">%s</text>'
                     % (x(i), height - bottom + 22, escape(label)))
    value_labels = []
    for si, (_name, color, vals) in enumerate(series):
        points = ' '.join('%.1f,%.1f' % (x(i), y(v)) for i, v in enumerate(vals))
        if len(vals) > 1:
            parts.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="3"/>' % (points, color))
        for i, v in enumerate(vals):
            parts.append('<circle cx="%.1f" cy="%.1f" r="5" fill="%s"/>' % (x(i), y(v), color))
            # La serie más alta del punto lleva su número arriba; las demás, abajo
            others = [vals2[i] for _n, _c, vals2 in series if i < len(vals2)]
            offset = -10 if v >= max(others) else 20
            value_labels.append((x(i), y(v) + offset, money(v, 0), color))
    parts.extend(_place_labels(value_labels, min_y=top - 6))
    parts.append('</svg>')
    return Markup(''.join(parts))


def hbar_list(items, width=560, row_height=34, max_value=None):
    """Barras horizontales con etiqueta y valor. items = [(etiqueta, valor, color)]."""
    label_w, value_w = 190, 130
    bar_space = width - label_w - value_w
    top = max([abs(v) for _l, v, _c in items] + [max_value or 0.0, 1.0])
    height = row_height * len(items) + 4
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
             'font-family="Helvetica, Arial, sans-serif">' % (width, height, width, height)]
    for i, (label, value, color) in enumerate(items):
        yy = i * row_height + 4
        bar = max(bar_space * abs(value or 0.0) / top, 2)
        parts.append('<text x="0" y="%d" font-size="13" fill="#1F2937">%s</text>' % (yy + 18, escape(label)))
        parts.append('<rect x="%d" y="%d" width="%.1f" height="%d" rx="3" fill="%s"/>'
                     % (label_w, yy + 4, bar, row_height - 12, color))
        parts.append('<text x="%.1f" y="%d" font-size="12" font-weight="bold" fill="#1F2937">%s</text>'
                     % (label_w + bar + 6, yy + 18, escape(money(value, 0))))
    parts.append('</svg>')
    return Markup(''.join(parts))


SIGN_GREEN, SIGN_RED = '#16A34A', '#DC2626'


def combo_chart(categories, bars=(), lines=(), right_lines=(), width=700, height=260):
    """Barras y líneas en la misma gráfica (19.0.14.0.0).

    bars:        [(nombre, color o 'sign', valores)] en el eje izquierdo ($);
                 'sign' = verde si ≥ 0, rojo si < 0 (p. ej. desviación).
    lines:       [(nombre, color, valores)] líneas en el eje izquierdo ($).
    right_lines: [(nombre, color, valores)] líneas en el eje derecho (%, 0.25 = 25 %).
    """
    bars, lines, right_lines = list(bars), list(lines), list(right_lines)
    left, right, top, bottom = 84, 58 if right_lines else 20, 40, 46
    plot_w, plot_h = width - left - right, height - top - bottom
    values = [v for _n, _c, vals in bars + lines for v in vals] or [0.0]
    low, high, step = _scale(min(values), max(values) * 1.08)
    span = (high - low) or 1.0
    ticks = int(round(span / step))
    right_values = [v for _n, _c, vals in right_lines for v in vals] or [0.0]
    # Eje derecho (%): mismas marcas que el izquierdo, de 0 (o el mínimo) a un máximo redondo
    r_low, r_high, _r_step = _scale(min(right_values), max(right_values) * 1.15, ticks)
    r_high = r_low + _r_step * ticks
    r_span = (r_high - r_low) or 1.0

    def y(v):
        return top + plot_h * (high - v) / span

    def yr(v):
        return top + plot_h * (r_high - v) / r_span

    groups = max(len(categories), 1)
    group_w = plot_w / groups

    def cx(i):
        return left + i * group_w + group_w / 2

    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
             'font-family="Helvetica, Arial, sans-serif">' % (width, height, width, height)]
    # Leyenda
    lx = left
    for name, color, _vals in bars:
        parts.append('<rect x="%d" y="6" width="14" height="14" rx="2" fill="%s"/>'
                     % (lx, SIGN_GREEN if color == 'sign' else color))
        parts.append('<text x="%d" y="18" font-size="13" fill="#374151">%s</text>' % (lx + 20, escape(name)))
        lx += 30 + 7 * len(name)
    for name, color, _vals in lines + right_lines:
        parts.append('<rect x="%d" y="11" width="18" height="4" fill="%s"/>' % (lx, color))
        parts.append('<circle cx="%d" cy="13" r="4" fill="%s"/>' % (lx + 9, color))
        parts.append('<text x="%d" y="18" font-size="13" fill="#374151">%s</text>' % (lx + 24, escape(name)))
        lx += 36 + 7 * len(name)
    # Ejes y líneas guía
    for i in range(ticks + 1):
        value = low + step * i
        yy = y(value)
        parts.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" stroke="#E5E7EB"/>' % (left, width - right, yy, yy))
        parts.append('<text x="%d" y="%.1f" font-size="12" fill="#6B7280" text-anchor="end">%s</text>'
                     % (left - 8, yy + 4, escape(short(value))))
        if right_lines:
            rv = r_low + r_span * i / ticks
            parts.append('<text x="%d" y="%.1f" font-size="12" fill="#6B7280">%s</text>'
                         % (width - right + 8, yr(rv) + 4, escape(pct(rv, 0))))
    parts.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" stroke="#9CA3AF"/>' % (left, width - right, y(0), y(0)))
    # Barras
    bar_w = min(70, group_w * 0.6 / max(len(bars), 1))
    labels, rects = [], []
    for gi, label in enumerate(categories):
        gx = cx(gi) - bar_w * len(bars) / 2
        for si, (_name, color, vals) in enumerate(bars):
            value = vals[gi] if gi < len(vals) else 0.0
            fill = (SIGN_RED if value < 0 else SIGN_GREEN) if color == 'sign' else color
            y0, y1 = sorted((y(0), y(value)))
            bx = gx + si * bar_w
            parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" rx="2"/>'
                         % (bx + 2, y0, bar_w - 4, max(y1 - y0, 0.5), fill))
            rects.append((bx + 2, y0 - 1, bx + bar_w - 2, max(y1, y0 + 2) + 1))
            if value:
                labels.append((bx + bar_w / 2, y(value) - 6 if value >= 0 else y(value) + 15,
                               money(value, 0), '#111827', 'up' if value >= 0 else 'down'))
        parts.append('<text x="%.1f" y="%d" font-size="13" fill="#374151" text-anchor="middle">%s</text>'
                     % (cx(gi), height - bottom + 22, escape(label)))
    # Líneas: la más alta de cada categoría lleva su número arriba del punto, las demás abajo
    points = [(color, [(cx(i), y(v), money(v, 0)) for i, v in enumerate(vals)]) for _n, color, vals in lines]
    points += [(color, [(cx(i), yr(v), pct(v)) for i, v in enumerate(vals)]) for _n, color, vals in right_lines]
    for color, pts in points:
        if len(pts) > 1:
            parts.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="3"/>'
                         % (' '.join('%.1f,%.1f' % (px, py) for px, py, _t in pts), color))
        for i, (px, py, text) in enumerate(pts):
            parts.append('<circle cx="%.1f" cy="%.1f" r="4.5" fill="%s"/>' % (px, py, color))
            highest = min(other[i][1] for _c, other in points if i < len(other))
            labels.append((px, py - 9 if py <= highest else py + 19, text, color))
    # Los números al final (encima de barras y líneas), sin encimarse entre sí
    # (las barras solo estorban a los números de las líneas, no a los suyos)
    bar_labels = _place_labels(labels[:len(labels) - sum(len(p) for _c, p in points)],
                               min_y=top, max_y=top + plot_h + 14)
    line_labels = labels[len(labels) - sum(len(p) for _c, p in points):]
    bar_boxes = [(x - 3.6 * len(t), yy - 12, x + 3.6 * len(t), yy + 2)
                 for x, yy, t, *_rest in labels[:len(labels) - len(line_labels)]]
    parts.extend(bar_labels)
    parts.extend(_place_labels(line_labels, obstacles=rects + bar_boxes, min_y=top, max_y=top + plot_h + 14))
    parts.append('</svg>')
    return Markup(''.join(parts))
