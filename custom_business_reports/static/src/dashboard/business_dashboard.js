/** @odoo-module **/
/**
 * Tableros DACSA (Etapa 6): acción cliente que pinta los tableros configurables.
 *
 * El cálculo se hace en Python (business.dashboard.get_dashboard_data); aquí
 * solo se dibuja: menú de tableros, barra de filtros, indicadores, gráficas
 * (Chart.js de Odoo), tablas ordenables con búsqueda y listados. Clic en un
 * valor, barra o renglón abre los registros que lo forman. Los
 * administradores pueden editar cada elemento o el tablero completo.
 */
import { Component, onWillStart, onWillUnmount, useRef, useState, useEffect } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { loadBundle } from "@web/core/assets";
import { _t } from "@web/core/l10n/translation";
import { router } from "@web/core/browser/router";
import { standardActionServiceProps } from "@web/webclient/actions/action_service";
import { ControlPanel } from "@web/search/control_panel/control_panel";
import { useSetupAction } from "@web/search/action_hook";
import { MultiRecordSelector } from "@web/core/record_selectors/multi_record_selector";
import { RecordSelector } from "@web/core/record_selectors/record_selector";
import { FormViewDialog } from "@web/views/view_dialogs/form_view_dialog";

// ---------------------------------------------------------------------------
// Formato de números
// ---------------------------------------------------------------------------
function formatValue(value, format, { abbreviate = false, currency = { symbol: "$", position: "before" } } = {}) {
    const number = Number(value || 0);
    if (format === "percent") {
        return `${(number * 100).toLocaleString("es-MX", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} %`;
    }
    if (format === "number1") {
        return number.toLocaleString("es-MX", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
    }
    const abs = Math.abs(number);
    const sign = number < 0 ? "-" : "";
    let text;
    if (abbreviate && abs >= 1e6) {
        text = `${(abs / 1e6).toLocaleString("es-MX", { maximumFractionDigits: 1 })} M`;
    } else if (abbreviate && abs >= 1e4) {
        text = `${(abs / 1e3).toLocaleString("es-MX", { maximumFractionDigits: 0 })} k`;
    } else if (format === "integer" || (format === "number" && Number.isInteger(abs))) {
        text = abs.toLocaleString("es-MX", { maximumFractionDigits: 0 });
    } else {
        text = abs.toLocaleString("es-MX", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    }
    if (format === "monetary") {
        return currency.position === "after" ? `${sign}${text} ${currency.symbol}` : `${sign}${currency.symbol}${text}`;
    }
    return `${sign}${text}`;
}

/**
 * Número sobre una barra o un punto (19.0.14.0.0). Con abbreviate = false va
 * completo: montos sin centavos ($20,408,720) y porcentajes con 2 decimales.
 */
function labelValue(value, format, { abbreviate = true, currency } = {}) {
    if (abbreviate || !["monetary", "number", "integer"].includes(format)) {
        return formatValue(value, format, { abbreviate, currency });
    }
    const number = Math.round(Number(value || 0));
    const text = Math.abs(number).toLocaleString("es-MX", { maximumFractionDigits: 0 });
    const sign = number < 0 ? "-" : "";
    if (format === "monetary") {
        return currency.position === "after" ? `${sign}${text} ${currency.symbol}` : `${sign}${currency.symbol}${text}`;
    }
    return `${sign}${text}`;
}

/** true si el color de texto del tema es claro (modo oscuro). */
function isLight(color) {
    const match = /rgba?\((\d+),\s*(\d+),\s*(\d+)/.exec(color || "") || [];
    const hex = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})/i.exec(color || "");
    const [r, g, b] = hex ? hex.slice(1).map((h) => parseInt(h, 16)) : match.slice(1).map(Number);
    return r !== undefined && (0.299 * r + 0.587 * g + 0.114 * b) > 150;
}

// ---------------------------------------------------------------------------
// Números sobre las barras (19.0.9.0.0): plugin propio de Chart.js, sin
// librerías extra. En barras apiladas el número va dentro del segmento.
// 19.0.14.0.0: en negritas y con un contorno del color del fondo para que se
// lean sobre las líneas guía; también sobre los puntos de las líneas (en las
// gráficas combinadas, la línea más alta lleva su número arriba del punto y
// las demás abajo, para que no se encimen).
// ---------------------------------------------------------------------------
function valueLabelsPlugin(formatter, color) {
    const halo = isLight(color) ? "rgba(17, 24, 39, 0.85)" : "rgba(255, 255, 255, 0.9)";
    return {
        id: "ccrValueLabels",
        afterDatasetsDraw(chart) {
            const { ctx } = chart;
            const horizontal = chart.options.indexAxis === "y";
            const area = chart.chartArea;
            ctx.save();
            ctx.font = "bold 12px sans-serif";
            ctx.lineJoin = "round";
            // Puntos de las líneas por grupo: para decidir quién va arriba y quién abajo
            const linePoints = {};
            const visible = (meta, datasetIndex, dataset) =>
                !meta.hidden && chart.isDatasetVisible(datasetIndex) && !dataset._compare;
            chart.data.datasets.forEach((dataset, datasetIndex) => {
                const meta = chart.getDatasetMeta(datasetIndex);
                if (visible(meta, datasetIndex, dataset) && meta.type === "line") {
                    meta.data.forEach((element, index) => {
                        (linePoints[index] = linePoints[index] || []).push(element.y);
                    });
                }
            });
            // 1. Se arma la lista de números (las barras primero, luego las líneas)
            const items = [];
            const bars = [];
            chart.data.datasets.forEach((dataset, datasetIndex) => {
                const meta = chart.getDatasetMeta(datasetIndex);
                // El comparativo no lleva números (se leen en la leyenda y al pasar el ratón)
                if (!visible(meta, datasetIndex, dataset)) {
                    return;
                }
                const isLine = meta.type === "line";
                const stacked = meta.type === "bar" && !!(chart.options.scales?.y?.stacked);
                meta.data.forEach((element, index) => {
                    if (!isLine && element.base !== undefined) {
                        const [x0, x1] = horizontal ? [Math.min(element.x, element.base), Math.max(element.x, element.base)]
                            : [element.x - (element.width || 0) / 2, element.x + (element.width || 0) / 2];
                        const [y0, y1] = horizontal ? [element.y - (element.height || 0) / 2, element.y + (element.height || 0) / 2]
                            : [Math.min(element.y, element.base), Math.max(element.y, element.base)];
                        bars.push([x0, y0, x1, y1]);
                    }
                    const value = dataset.data[index];
                    if (!value) {
                        return;
                    }
                    const text = formatter(value, dataset);
                    const width = ctx.measureText(text).width;
                    const { x, y } = element.tooltipPosition();
                    if (isLine) {
                        // La línea más alta del grupo arriba del punto; las demás, abajo
                        const ys = linePoints[index] || [y];
                        const top = Math.min(...ys) === y;
                        const lineColor = Array.isArray(dataset.borderColor) ? color : dataset.borderColor;
                        items.push({ text, width, x, y: top ? y - 7 : y + 7, align: "center",
                            baseline: top ? "bottom" : "top", fill: lineColor || color, line: true });
                    } else if (stacked) {
                        // Dentro del segmento si cabe
                        const height = Math.abs(element.base - element.y);
                        if (height < 14 || width > (element.width || 0) - 4) {
                            return;
                        }
                        items.push({ text, width, x, y: (element.y + element.base) / 2, align: "center",
                            baseline: "middle", fill: "#fff", noHalo: true, fixed: true });
                    } else if (horizontal) {
                        items.push({ text, width, x: value < 0 ? x - 4 : x + 4, y, align: value < 0 ? "right" : "left",
                            baseline: "middle", fill: color });
                    } else {
                        // Positivas arriba de la barra; negativas abajo
                        items.push({ text, width, x, y: value < 0 ? y + 3 : y - 3, align: "center",
                            baseline: value < 0 ? "top" : "bottom", fill: color, dir: value < 0 ? 1 : -1 });
                    }
                });
            });
            // 2. Se acomodan para que no se encimen entre sí (ni los de las líneas con las barras)
            const box = (item, y) => {
                const x0 = item.align === "center" ? item.x - item.width / 2
                    : item.align === "right" ? item.x - item.width : item.x;
                const y0 = item.baseline === "bottom" ? y - 13 : item.baseline === "top" ? y : y - 7;
                return [x0 - 1, y0, x0 + item.width + 1, y0 + 13];
            };
            const hits = (a, b) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];
            const placed = [];
            const ordered = items.filter((i) => !i.line).concat(items.filter((i) => i.line));
            for (const item of ordered) {
                let y = item.y;
                if (!item.fixed && !horizontal) {
                    const obstacles = item.line ? placed.concat(bars) : placed;
                    // Las de las barras se mueven primero hacia afuera de la barra; las de las líneas, hacia abajo
                    const steps = item.dir ? [0, 14, 28, 42, -14, -28] : [0, 14, -14, 28, -28, 42, -42];
                    for (const step of steps) {
                        const shift = step * (item.dir || 1);
                        const candidate = box(item, item.y + shift);
                        if (candidate[1] < area.top - 18 || candidate[3] > area.bottom + 16) {
                            continue;
                        }
                        if (!obstacles.some((b) => hits(candidate, b))) {
                            y = item.y + shift;
                            break;
                        }
                    }
                }
                placed.push(box(item, y));
                // 3. Se dibuja: contorno del color del fondo y el número encima
                ctx.textAlign = item.align;
                ctx.textBaseline = item.baseline;
                if (!item.noHalo) {
                    ctx.lineWidth = 3;
                    ctx.strokeStyle = halo;
                    ctx.strokeText(item.text, item.x, y);
                }
                ctx.fillStyle = item.fill;
                ctx.fillText(item.text, item.x, y);
            }
            ctx.restore();
        },
    };
}

// ---------------------------------------------------------------------------
// Gráfica (Chart.js)
// ---------------------------------------------------------------------------
class DashboardChart extends Component {
    static template = "custom_business_reports.DashboardChart";
    static props = { widget: Object, currency: Object, onClick: Function, compareLabel: { type: String, optional: true } };

    setup() {
        this.canvasRef = useRef("canvas");
        onWillStart(() => loadBundle("web.chartjs_lib"));
        // Se vuelve a dibujar cada vez que cambian los datos del elemento
        useEffect(() => {
            this.renderChart();
            return () => this.chart?.destroy();
        }, () => [this.props.widget]);
        onWillUnmount(() => this.chart?.destroy());
    }

    renderChart() {
        if (!this.canvasRef.el) {
            return;
        }
        this.chart?.destroy();
        // Colores de textos y líneas según el tema (claro u oscuro) de Odoo
        const textColor = getComputedStyle(this.canvasRef.el).color || "#374151";
        this.chart = new window.Chart(this.canvasRef.el, buildChartConfig(this.props.widget, {
            currency: this.props.currency,
            compareLabel: this.props.compareLabel,
            textColor,
            onClick: (params) => this.props.onClick(params),
        }));
    }
}

/** Color con transparencia para la serie del comparativo (#RRGGBB → #RRGGBBAA). */
function fade(color, alpha = "66") {
    return /^#[0-9a-fA-F]{6}$/.test(color || "") ? `${color}${alpha}` : color;
}

/**
 * Configuración de Chart.js de un elemento. La usan la pantalla y la
 * exportación a PDF (que dibuja la misma gráfica en colores claros).
 * Con comparativo, cada serie lleva su gemela del otro periodo: más clara y,
 * en líneas, punteada; en barras apiladas va en su propia pila.
 */
const SIGN_GREEN = "#16A34A";
const PIE_PALETTE = ["#2F5BEA", "#E8556F", "#F59E0B", "#10B981", "#8B5CF6", "#06B6D4", "#6B7280", "#EC4899",
    "#84CC16", "#F97316", "#14B8A6", "#A855F7"];
const SIGN_RED = "#DC2626";

/**
 * 19.0.14: aire en el eje de valores para los números sobre las barras y los
 * puntos (arriba y, si el eje no empieza en cero, también abajo).
 */
function padScale(ratio) {
    return (scale) => {
        const pad = ((scale.max - scale.min) || Math.abs(scale.max) || 1) * ratio;
        scale.max += pad;
        if (scale.min !== 0) {
            scale.min -= pad;
        }
    };
}

export function buildChartConfig(w, { currency, compareLabel = "", textColor = "#374151",
    gridColor = "rgba(128, 128, 128, 0.2)", onClick = null, animation = true } = {}) {
    const pie = ["pie", "doughnut"].includes(w.chart_type);
    const type = pie ? w.chart_type : w.chart_type === "line" ? "line" : "bar";
    const stacked = w.chart_type === "bar_stacked";
    const fmt = (v) => formatValue(v, w.format, { abbreviate: true, currency });
    const fmtRight = (v) => formatValue(v, w.right_format, { abbreviate: true, currency });
    const compare = pie ? [] : (w.compare_datasets || []);
    const all = w.datasets.concat(compare);
    // Gráfica combinada: alguna medida en el eje derecho (p. ej. monto junto a un conteo)
    const hasRight = !pie && all.some((d) => d.right_axis);
    // Conteos: marcas del eje sin decimales (evita 0.5, 1.5 o números repetidos)
    const onlyIntegers = (list) => list.every((d) => d.data.every((v) => Number.isInteger(Number(v || 0))));
    const leftPrecision = onlyIntegers(all.filter((d) => !(hasRight && d.right_axis))) ? 0 : undefined;
    const rightPrecision = onlyIntegers(all.filter((d) => d.right_axis)) ? 0 : undefined;
    // Pastel / dona: un color por rebanada (configurable en "Series (orden y colores)")
    const sliceColors = w.slice_colors && w.slice_colors.length ? w.slice_colors
        : w.datasets.map((d) => d.color).concat(PIE_PALETTE);
    const toDataset = (d, isCompare) => {
        // Cada medida puede dibujarse como barra o como línea (p. ej. la meta mensual)
        const seriesType = pie ? type : d.series_type || type;
        let color = isCompare ? fade(d.color) : d.color;
        // Medida con color por signo: cada barra en verde (≥ 0) o rojo (< 0)
        if (!pie && seriesType !== "line" && d.color_mode === "sign") {
            color = d.data.map((v) => {
                const base = Number(v || 0) < 0 ? SIGN_RED : SIGN_GREEN;
                return isCompare ? fade(base) : base;
            });
        }
        let stack;
        if (stacked) {
            stack = seriesType === "line" ? `line-${d.measure_id}${isCompare ? "-c" : ""}` : (isCompare ? "comp" : "actual");
        }
        return {
            type: seriesType,
            label: isCompare ? `${d.label} · ${compareLabel}` : d.label,
            data: d.data,
            backgroundColor: pie ? sliceColors : color,
            borderColor: pie ? "#fff" : (isCompare && !Array.isArray(color) ? d.color : color),
            borderWidth: seriesType === "line" ? 2 : 1,
            borderDash: isCompare && seriesType === "line" ? [5, 4] : undefined,
            pointRadius: seriesType === "line" ? 3 : undefined,
            fill: false,
            tension: type === "line" ? 0.25 : 0,
            // Las líneas se dibujan encima de las barras
            order: seriesType === "line" && type !== "line" ? 0 : 1,
            yAxisID: hasRight && d.right_axis ? "y1" : "y",
            stack,
            _measure: d.measure_id,
            _group2: d.group2,
            _format: d.format,
            // Color por signo: en la leyenda va en verde (como en la gráfica de ejemplo)
            _sign: !pie && seriesType !== "line" && d.color_mode === "sign",
            _compare: isCompare,
        };
    };
    let datasets = w.datasets.map((d) => toDataset(d, false)).concat(compare.map((d) => toDataset(d, true)));
    // _seq: orden de la lista (leyenda y tooltip siempre en ese orden)
    datasets.forEach((d, i) => { d._seq = i; });
    if (stacked && w.stack_top_first) {
        // Chart.js apila en el orden de los datasets: invertirlo deja la primera serie arriba
        datasets = datasets.slice().reverse();
    }
    const plugins = [];
    if (w.show_values && !pie) {
        // 19.0.14: completos si el elemento no abrevia (Reporte semanal Dirección)
        const abbreviate = w.abbreviate !== false;
        plugins.push(valueLabelsPlugin(
            (value, dataset) => labelValue(value, dataset._format || w.format, { abbreviate, currency }),
            textColor,
        ));
    }
    return {
        type,
        data: { labels: w.labels, datasets },
        plugins,
        options: {
            animation: animation ? undefined : false,
            maintainAspectRatio: false,
            // Espacio arriba para los números sobre las barras (y a la derecha en las horizontales)
            layout: w.show_values ? { padding: {
                top: 8,
                left: 8,
                right: w.chart_type === "hbar" ? (w.abbreviate === false ? 110 : 40) : 16,
                bottom: (w.datasets || []).some((d) => (d.data || []).some((v) => Number(v) < 0)) ? 16 : 0,
            } } : {},
            indexAxis: w.chart_type === "hbar" ? "y" : "x",
            color: textColor,
            plugins: {
                legend: {
                    display: w.legend || compare.length > 0,
                    position: "top",
                    // En el orden de las medidas (Chart.js los ordena por la capa de dibujo)
                    labels: { color: textColor, sort: (a, b, data) => {
                        const seq = (item) => (data.datasets[item.datasetIndex] || {})._seq ?? item.datasetIndex;
                        return seq(a) - seq(b);
                    }, generateLabels: (chart) => {
                        const items = window.Chart.defaults.plugins.legend.labels.generateLabels(chart);
                        for (const item of items) {
                            if ((chart.data.datasets[item.datasetIndex] || {})._sign) {
                                item.fillStyle = item.strokeStyle = SIGN_GREEN;
                            }
                        }
                        return items;
                    } },
                },
                tooltip: {
                    callbacks: {
                        label: (ctx) => {
                            // 19.0.14: en el tooltip, el número completo
                            const value = formatValue(ctx.raw, ctx.dataset._format || w.format, { abbreviate: false, currency });
                            if (!pie) {
                                return `${ctx.dataset.label}: ${value}`;
                            }
                            // Pastel: rebanada, valor y % del total
                            const total = ctx.dataset.data.reduce((a, b) => a + (Number(b) || 0), 0);
                            const pct = total ? (100 * (Number(ctx.raw) || 0) / total).toFixed(1) : "0.0";
                            return `${ctx.label}: ${value} (${pct} %)`;
                        },
                    },
                },
            },
            scales: pie ? {} : {
                x: {
                    stacked,
                    // 19.0.14: aire en el eje de valores para que los números no se salgan ni pisen la leyenda
                    afterDataLimits: w.show_values && w.chart_type === "hbar" ? padScale(0.08) : undefined,
                    grid: { color: gridColor },
                    ticks: w.chart_type === "hbar" ? { callback: fmt, color: textColor, precision: leftPrecision } : { color: textColor },
                },
                y: {
                    stacked,
                    afterDataLimits: w.show_values && w.chart_type !== "hbar" ? padScale(0.12) : undefined,
                    grid: { color: gridColor },
                    ticks: w.chart_type === "hbar" ? { color: textColor } : { callback: fmt, color: textColor, precision: leftPrecision },
                },
                ...(hasRight ? {
                    y1: {
                        position: "right",
                        beginAtZero: true,
                        afterDataLimits: w.show_values ? padScale(0.15) : undefined,
                        grid: { drawOnChartArea: false },
                        ticks: { callback: fmtRight, color: textColor, precision: rightPrecision },
                    },
                } : {}),
            },
            onClick: (event, elements) => {
                if (!onClick || !elements.length) {
                    return;
                }
                const { datasetIndex, index } = elements[0];
                const dataset = datasets[datasetIndex];
                if (dataset._compare) {
                    return;     // el detalle abre los registros del periodo actual
                }
                onClick({
                    group_key: w.keys[index],
                    measure_id: dataset._measure,
                    group2_key: dataset._group2,
                });
            },
        },
    };
}

/** Imagen PNG (data URL) de una gráfica en colores claros, para el PDF. */
export function chartImage(w, { currency, compareLabel, width = 1100, height = 380 }) {
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const config = buildChartConfig(w, { currency, compareLabel, textColor: "#374151",
        gridColor: "rgba(0, 0, 0, 0.12)", animation: false });
    config.options.responsive = false;
    config.options.devicePixelRatio = 1.5;
    const chart = new window.Chart(canvas, config);
    const url = chart.toBase64Image("image/png");
    chart.destroy();
    return url;
}

// ---------------------------------------------------------------------------
// Tabla (ordenable y con búsqueda)
// ---------------------------------------------------------------------------
class DashboardTable extends Component {
    static template = "custom_business_reports.DashboardTable";
    static props = { widget: Object, currency: Object, onClick: Function };

    setup() {
        this.state = useState({ search: "", sortIndex: null, sortAsc: false });
    }

    /** Clic en el nombre del renglón o en una celda: abre los registros que forman el valor. */
    open(target, ev) {
        ev?.stopPropagation();
        if (target?.click) {
            this.props.onClick(target.click);
        }
    }

    get rows() {
        let rows = this.props.widget.rows;
        if (this.props.widget.transposed) {
            // Grupos en columnas: los renglones son las medidas, en el orden configurado
            return rows;
        }
        const search = this.state.search.trim().toLowerCase();
        if (search) {
            rows = rows.filter((row) => String(row.label).toLowerCase().includes(search));
        }
        if (this.state.sortIndex !== null) {
            const i = this.state.sortIndex;
            const sign = this.state.sortAsc ? 1 : -1;
            rows = [...rows].sort((a, b) => {
                const va = i === -1 ? a.label : a.cells[i].value;
                const vb = i === -1 ? b.label : b.cells[i].value;
                return (va > vb ? 1 : va < vb ? -1 : 0) * sign;
            });
        }
        return rows;
    }

    sortBy(index) {
        if (this.state.sortIndex === index) {
            this.state.sortAsc = !this.state.sortAsc;
        } else {
            this.state.sortIndex = index;
            this.state.sortAsc = index === -1;
        }
    }

    format(cell, column) {
        return formatValue(cell.value, cell.format || column.format, { currency: this.props.currency });
    }

    /** Valor del comparativo de una celda ("vs $1.2 M"), o vacío si no hay. */
    compareText(row, index, cell, column) {
        const value = row.compare?.[index];
        if (value === undefined || value === null) {
            return "";
        }
        return `vs ${formatValue(value, cell.format || column.format, { abbreviate: true, currency: this.props.currency })}`;
    }

    cellClass(cell) {
        const total = cell.total ? " o_bd_total_cell" : "";
        return (cell.state === "good" ? "o_bd_good" : cell.state === "bad" ? "o_bd_bad" : "") + total;
    }
}

// ---------------------------------------------------------------------------
// Acción principal
// ---------------------------------------------------------------------------
export class BusinessDashboardAction extends Component {
    static template = "custom_business_reports.BusinessDashboard";
    static components = { ControlPanel, DashboardChart, DashboardTable, MultiRecordSelector, RecordSelector };
    static props = { ...standardActionServiceProps };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.state = useState({
            dashboards: [],
            activeId: null,
            data: null,
            filterValues: {},
            loading: false,
            sidebar: true,
            // Comparativo (19.0.11.0.0): {mode, from, to, filter_id, record_id}
            compare: {},
            exporting: false,
        });
        useSetupAction({
            getLocalState: () => ({ dashboardId: this.state.activeId, filterValues: this.state.filterValues,
                compare: this.state.compare }),
        });
        onWillStart(async () => {
            await this.loadList();
            const saved = this.props.state || {};
            const params = this.props.action.params || {};
            const context = this.props.action.context || {};
            const byXmlid = params.dashboard_xmlid && this.state.dashboards.find((d) => d.xmlid === params.dashboard_xmlid);
            const wanted = saved.dashboardId || params.dashboard_id || byXmlid?.id || context.dashboard_id ||
                router.current.dashboard_id;
            const first = this.state.dashboards[0];
            const id = this.state.dashboards.find((d) => d.id === Number(wanted)) ? Number(wanted) : first?.id;
            // 19.0.15.0.0: el menú pide un tablero que el usuario no tiene asignado
            const askedId = params.dashboard_xmlid ? byXmlid?.id : params.dashboard_id;
            if ((params.dashboard_xmlid || params.dashboard_id) &&
                    !this.state.dashboards.find((d) => d.id === Number(askedId))) {
                this.notification.add(
                    _t("No tienes acceso a este tablero. Pide al administrador de Tableros DACSA que te agregue."),
                    { type: "warning" }
                );
            }
            this.state.filterValues = saved.filterValues || params.filter_values || {};
            this.state.compare = saved.compare || {};
            if (id) {
                await this.openDashboard(id, { keepFilters: true });
            }
        });
        useEffect(
            () => router.pushState({ dashboard_id: this.state.activeId }),
            () => [this.state.activeId]
        );
    }

    // ---------------- Datos ----------------
    async loadList() {
        this.state.dashboards = await this.orm.call("business.dashboard", "get_dashboard_list", []);
    }

    get groupedDashboards() {
        const groups = {};
        for (const dashboard of this.state.dashboards) {
            const key = dashboard.category || _t("Tableros");
            (groups[key] = groups[key] || []).push(dashboard);
        }
        return Object.entries(groups).map(([name, items]) => ({ name, items }));
    }

    async openDashboard(id, { keepFilters = false } = {}) {
        if (!keepFilters || id !== this.state.activeId) {
            if (!keepFilters) {
                this.state.filterValues = {};
                this.state.compare = {};
            }
        }
        this.state.activeId = id;
        await this.reload();
    }

    async reload() {
        if (!this.state.activeId) {
            return;
        }
        this.state.loading = true;
        try {
            const data = await this.orm.call("business.dashboard", "get_dashboard_data",
                [[this.state.activeId]], { filter_values: this.state.filterValues, compare: this.compareArg });
            this.state.data = data;
            // Guarda los valores efectivos (incluye los de omisión)
            const values = {};
            for (const flt of data.filters) {
                values[flt.id] = flt.value;
            }
            this.state.filterValues = values;
        } finally {
            this.state.loading = false;
        }
    }

    // ---------------- Filtros ----------------
    setFilter(filter, value) {
        this.state.filterValues = { ...this.state.filterValues, [filter.id]: value };
        this.reload();
    }

    setPeriod(filter, preset) {
        const current = this.state.filterValues[filter.id] || {};
        this.setFilter(filter, { ...current, preset });
    }

    setPeriodDate(filter, key, ev) {
        const current = this.state.filterValues[filter.id] || {};
        this.setFilter(filter, { ...current, preset: "custom", [key]: ev.target.value || false });
    }

    toggleSelection(filter, value) {
        const current = new Set(this.state.filterValues[filter.id] || []);
        current.has(value) ? current.delete(value) : current.add(value);
        this.setFilter(filter, [...current]);
    }

    onTextFilter(filter, ev) {
        if (ev.key === "Enter" || ev.type === "change") {
            this.setFilter(filter, ev.target.value);
        }
    }

    clearFilters() {
        this.state.filterValues = {};
        this.state.compare = {};
        this.reload();
    }

    // ---------------- Comparativo ----------------
    /** Lo que se manda al servidor: nada si no hay comparativo completo. */
    get compareArg() {
        const c = this.state.compare || {};
        if (!c.mode) {
            return null;
        }
        if (c.mode === "custom" && !(c.from && c.to)) {
            return null;
        }
        if (c.mode === "record" && !c.record_id) {
            return null;
        }
        return c;
    }

    get compareChoices() {
        const options = this.state.data?.compare_options || {};
        const choices = [{ key: "", label: _t("Sin comparativo") }];
        if (options.date) {
            choices.push({ key: "previous_period", label: _t("Periodo anterior") });
            choices.push({ key: "previous_year", label: _t("Mismo periodo del año anterior") });
            choices.push({ key: "custom", label: _t("Otras fechas…") });
        }
        for (const rec of options.records || []) {
            choices.push({ key: `record:${rec.filter_id}`, label: _t("Otra %s…", rec.name.toLowerCase()), record: rec });
        }
        return choices;
    }

    get compareKey() {
        const c = this.state.compare || {};
        return c.mode === "record" ? `record:${c.filter_id}` : c.mode || "";
    }

    get compareRecordOption() {
        const c = this.state.compare || {};
        return (this.state.data?.compare_options?.records || []).find((r) => r.filter_id === c.filter_id);
    }

    get compareLabel() {
        return this.state.data?.compare?.label || "";
    }

    setCompareMode(key) {
        if (key.startsWith("record:")) {
            this.state.compare = { mode: "record", filter_id: Number(key.split(":")[1]), record_id: false };
            return;     // espera a que se elija el registro
        }
        this.state.compare = key ? { ...this.state.compare, mode: key, filter_id: false, record_id: false } : {};
        if (key !== "custom" || (this.state.compare.from && this.state.compare.to)) {
            this.reload();
        }
    }

    setCompareDate(key, ev) {
        this.state.compare = { ...this.state.compare, [key]: ev.target.value || false };
        if (this.compareArg) {
            this.reload();
        }
    }

    setCompareRecord(id) {
        this.state.compare = { ...this.state.compare, record_id: id || false };
        this.reload();
    }

    compareKpiText(widget) {
        const c = widget.compare;
        if (!c) {
            return "";
        }
        const value = formatValue(c.value, widget.format, { abbreviate: widget.abbreviate, currency: this.currency });
        return `vs ${value}${c.secondary ? " · " + c.secondary : ""}`;
    }

    compareDeltaText(widget) {
        const delta = widget.compare?.delta;
        if (delta === false || delta === undefined || delta === null) {
            return "";
        }
        return `${delta >= 0 ? "+" : ""}${(delta * 100).toLocaleString("es-MX", { maximumFractionDigits: 1 })} %`;
    }

    // ---------------- Exportar (19.0.11.0.0) ----------------
    async exportXlsx() {
        await this._export("export_xlsx", {});
    }

    async exportPdf() {
        // Cada gráfica se dibuja aparte en colores claros y viaja como imagen
        await loadBundle("web.chartjs_lib");
        const images = {};
        for (const widget of this.state.data.widgets) {
            if (widget.type === "chart" && !widget.error && widget.labels.length) {
                const width = Math.round(1100 * widget.width / 12) + 120;
                images[widget.id] = chartImage(widget, { currency: this.currency, compareLabel: this.compareLabel,
                    width, height: widget.height || 320 });
            }
        }
        await this._export("export_pdf", { images });
    }

    async _export(method, extra) {
        if (!this.state.activeId || this.state.exporting) {
            return;
        }
        this.state.exporting = true;
        try {
            const action = await this.orm.call("business.dashboard", method, [[this.state.activeId]], {
                filter_values: this.state.filterValues, compare: this.compareArg, ...extra,
            });
            await this.action.doAction(action);
        } finally {
            this.state.exporting = false;
        }
    }

    // ---------------- Detalle ----------------
    async drilldown(widget, { group_key = null, measure_id = null, group2_key = null } = {}) {
        const action = await this.orm.call("business.dashboard.widget", "get_drilldown_action", [[widget.id]], {
            filter_values: this.state.filterValues, group_key, measure_id, group2_key,
        });
        this.action.doAction(action);
    }

    async openRecord(widget, record) {
        const action = await this.orm.call("business.dashboard.widget", "get_record_action", [[widget.id], record.id]);
        this.action.doAction(action);
    }

    // ---------------- Configuración ----------------
    editWidget(widget) {
        this.dialog.add(FormViewDialog, {
            resModel: "business.dashboard.widget",
            resId: widget.id,
            title: _t("Configurar elemento"),
            onRecordSaved: () => this.reload(),
        });
    }

    addWidget() {
        this.dialog.add(FormViewDialog, {
            resModel: "business.dashboard.widget",
            title: _t("Nuevo elemento"),
            context: { default_dashboard_id: this.state.activeId },
            onRecordSaved: () => this.reload(),
        });
    }

    configureDashboard() {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "business.dashboard",
            res_id: this.state.activeId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    // ---------------- Ayudas para la plantilla ----------------
    get currency() {
        return this.state.data?.currency || { symbol: "$", position: "before" };
    }

    kpiText(widget) {
        return formatValue(widget.value, widget.format, { abbreviate: widget.abbreviate, currency: this.currency });
    }

    kpiFull(widget) {
        return formatValue(widget.value, widget.format, { currency: this.currency });
    }

    listCell(column, value) {
        if (column.type === "float" && column.digits !== undefined && value !== "") {
            // Decimales del campo (p. ej. semanas con 1 decimal)
            return Number(value).toLocaleString("es-MX", {
                minimumFractionDigits: column.digits, maximumFractionDigits: column.digits,
            });
        }
        if (column.type === "monetary" && value !== "") {
            // Montos completos sin centavos, como en el reporte comercial ($2,245,193)
            const amount = Math.round(Number(value));
            const text = Math.abs(amount).toLocaleString("es-MX", { maximumFractionDigits: 0 });
            const sign = amount < 0 ? "-" : "";
            return this.currency.position === "after" ? `${sign}${text} ${this.currency.symbol}` : `${sign}${this.currency.symbol}${text}`;
        }
        if (["float", "monetary", "integer"].includes(column.type) && value !== "") {
            return formatValue(value, column.type === "monetary" ? "monetary" : column.type === "integer" ? "integer" : "number",
                { currency: this.currency });
        }
        return value;
    }

    widgetClass(widget) {
        return `o_bd_widget o_bd_${widget.type} o_bd_col_${widget.width}`;
    }
}

registry.category("actions").add("business_dashboard", BusinessDashboardAction);
