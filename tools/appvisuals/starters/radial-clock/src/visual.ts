/*
 *  Radial clock (pbip-kit starter `radial-clock`): 24 hour slices around a dial. Slice length is the hour's count
 *  (departures), colour is its average (delay) in fixed steps. On load a clock hand sweeps the day and the slices grow
 *  as it passes, then the busiest hour pulses gently; with a second series (Departures2, Delay2) it draws two dials
 *  that open by splitting one dial in two. A click filters the page on the hour (filter mode, like a slicer) and a
 *  chip says what is picked, with Clear; hovering shows the report-page tooltip for that hour. Reduce motion (the
 *  pane switch or the system setting) draws the final state at once. Built on the kit runtime in ./kit.
 */
import powerbi from "powerbi-visuals-api";
import { FormattingSettingsService } from "powerbi-visuals-utils-formattingmodel";
import { valueFormatter } from "powerbi-visuals-utils-formattingutils";
import { select, Selection } from "d3-selection";
import { arc as d3arc } from "d3-shape";
import "../style/visual.less";

import { ClockSettings, STEP_DEFAULTS } from "./settings";
import { registerFonts } from "./kit/fonts";
import { systemPrefersReducedMotion } from "./kit/motion";
import { applyFilter, filterValues, targetOf, columnOf } from "./kit/filter";

import IVisual = powerbi.extensibility.visual.IVisual;
import IVisualHost = powerbi.extensibility.visual.IVisualHost;
import VisualConstructorOptions = powerbi.extensibility.visual.VisualConstructorOptions;
import VisualUpdateOptions = powerbi.extensibility.visual.VisualUpdateOptions;
import ISelectionId = powerbi.visuals.ISelectionId;
import ISelectionManager = powerbi.extensibility.ISelectionManager;

type Svg = Selection<SVGSVGElement, unknown, null, undefined>;
type G = Selection<SVGGElement, unknown, null, undefined>;

interface Hour { hour: number; label: string; id: ISelectionId; dep: number[]; delay: Array<number | null> }
interface Series { name: string; total: number; busiest: number; worst: number | null }

const HOURS = 24;
/** v1.13.11: each slice is centred on its hour, so 12a is straight up: hour h spans h - 0.5 to h + 0.5. */
const ang = (h: number): number => h / HOURS * 2 * Math.PI;
const short = (h: number): string => `${h % 12 || 12}${h < 12 ? "a" : "p"}`;
const long = (h: number): string => `${h % 12 || 12} ${h < 12 ? "AM" : "PM"}`;

export class Visual implements IVisual {
    private host: IVisualHost;
    private sel: ISelectionManager;
    private root: HTMLElement;
    private svg: Svg;
    private chipEl: HTMLDivElement;
    private fmt = new FormattingSettingsService();
    private s = new ClockSettings();
    private dv: powerbi.DataView;
    private hours: Hour[] = [];
    private series: Series[] = [];
    private picked = new Set<number>();
    private opened = false;            // the opening played (once per visual instance)
    private phase = "idle";
    private timers: number[] = [];
    private raf = 0;
    private size = "";
    private fDep = valueFormatter.create({ format: "#,0" });
    private fDelay = valueFormatter.create({ format: "0" });

    constructor(options: VisualConstructorOptions) {
        this.host = options.host;
        this.sel = this.host.createSelectionManager();
        registerFonts();
        // the kit's root element: the harness and every kit visual hang their debug hooks (kitState) on .kit-root
        this.root = select(options.element).append("div").classed("kit-root rc-root", true).node();
        this.svg = select(this.root).append("svg").classed("rc-svg", true).attr("role", "group");
        this.chipEl = select(this.root).append("div").classed("rc-chip", true).node();
        this.svg.on("click", (e: MouseEvent) => {
            if (e.target === this.svg.node()) {
                this.pick(null);
            }
        });
        this.sel.registerOnSelectCallback(() => this.draw(false));
        (this.root as unknown as { kitState: () => object }).kitState = () => ({
            hours: this.hours.length, dials: this.series.length, picked: [...this.picked], phase: this.phase,
            busiest: this.series.map(x => x.busiest), worst: this.series.map(x => x.worst)
        });
    }

    public update(options: VisualUpdateOptions): void {
        this.host.eventService.renderingStarted(options);
        try {
            this.dv = options.dataViews && options.dataViews[0];
            this.s = this.fmt.populateFormattingSettingsModel(ClockSettings, this.dv);
            this.read(this.dv);
            // our own filter coming back (a bookmark, a reopen, another page): show it
            const vals = filterValues(options.jsonFilters);
            this.picked = new Set((vals || []).map(Number).filter(h => this.hours.some(x => x.hour === h)));
            const size = `${options.viewport.width}x${options.viewport.height}`;
            const resized = size !== this.size;
            this.size = size;
            this.svg.attr("width", options.viewport.width).attr("height", options.viewport.height);
            this.draw(!this.opened && this.hours.length > 0 && this.motionOn());
            if (this.hours.length) {
                this.opened = true;
            }
            if (resized) {
                this.chip();
            }
            this.host.eventService.renderingFinished(options);
        } catch (e) {
            this.host.eventService.renderingFailed(options, String(e));
        }
    }

    public getFormattingModel(): powerbi.visuals.FormattingModel {
        return this.fmt.buildFormattingModel(this.s);
    }

    public destroy(): void {
        this.stop();
    }

    // ------------------------------------------------------------------ data
    private read(dv: powerbi.DataView): void {
        this.hours = [];
        this.series = [];
        const cat = dv?.categorical;
        const hourCol = (cat?.categories || []).find(c => c.source.roles?.Hour);
        if (!hourCol) {
            return;
        }
        const labelCol = (cat.categories || []).find(c => c.source.roles?.HourLabel);
        const val = (role: string) => (cat.values || []).find(v => v.source.roles && v.source.roles[role]);
        const dep = [val("Departures"), val("Departures2")];
        const del = [val("Delay"), val("Delay2")];
        const names = [val("Label"), val("Label2")];
        const n = dep[1] ? 2 : 1;
        if (del[0]?.source.format) {
            this.fDelay = valueFormatter.create({ format: "0" });
        }
        for (let i = 0; i < hourCol.values.length; i++) {
            const h = Number(hourCol.values[i]);
            if (!Number.isFinite(h)) {
                continue;
            }
            let b = this.host.createSelectionIdBuilder();
            for (const c of cat.categories) {
                b = b.withCategory(c, i);
            }
            this.hours.push({
                hour: h, label: labelCol ? String(labelCol.values[i]) : long(h), id: b.createSelectionId(),
                dep: [0, 1].slice(0, n).map(k => Number(dep[k]?.values[i]) || 0),
                delay: [0, 1].slice(0, n).map(k => (del[k]?.values[i] == null ? null : Number(del[k].values[i])))
            });
        }
        this.hours.sort((a, b) => a.hour - b.hour);
        const share = Math.max(0, this.s.interaction.minShare.value) / 100;
        for (let k = 0; k < n; k++) {
            const total = this.hours.reduce((t, x) => t + x.dep[k], 0);
            if (!total) {
                this.series.push({ name: "", total: 0, busiest: -1, worst: null });
                continue;
            }
            const busiest = this.hours.reduce((a, x) => (x.dep[k] > a.dep[k] ? x : a)).hour;
            const busy = this.hours.filter(x => x.dep[k] >= share * total && x.delay[k] != null);
            const worst = busy.length ? busy.reduce((a, x) => (x.delay[k] > a.delay[k] ? x : a)).hour : null;
            const nm = names[k]?.values.find(v => v != null);
            this.series.push({ name: nm == null ? "" : String(nm), total, busiest, worst });
        }
        if (this.series.every(x => !x.total)) {
            this.hours = [];
        }
    }

    private steps(): string[] {
        const c = this.s.scale;
        return [c.step1, c.step2, c.step3, c.step4, c.step5, c.step6].map((p, i) => p.value.value || STEP_DEFAULTS[i]);
    }

    private bins(): number[] {
        const b = String(this.s.scale.bins.value || "").split(",").map(Number).filter(Number.isFinite);
        return b.length === 6 ? b : [0, 5, 10, 15, 25, 35];
    }

    private colourOf(d: number | null): string {
        const steps = this.steps(), bins = this.bins();
        if (d == null) {
            return this.s.colors.grid.value.value;
        }
        let i = 0;
        bins.forEach((b, k) => { if (d >= b) { i = k; } });
        return steps[i];
    }

    private motionOn(): boolean {
        return this.s.motion.animate.value && !this.s.motion.reduceMotion.value && !systemPrefersReducedMotion();
    }

    // ------------------------------------------------------------------ drawing
    private stop(): void {
        this.timers.forEach(t => window.clearTimeout(t));
        this.timers = [];
        if (this.raf) {
            window.cancelAnimationFrame(this.raf);
            this.raf = 0;
        }
    }

    private draw(opening: boolean): void {
        this.stop();
        const W = Number(this.svg.attr("width")) || 0, H = Number(this.svg.attr("height")) || 0;
        const c = this.s.colors, px = this.s.fonts.size.value * 4 / 3;
        this.root.style.fontFamily = String(this.s.fonts.family.value);
        this.svg.selectAll("*").remove();
        if (!this.hours.length) {
            this.phase = "empty";
            this.svg.attr("aria-label", "Radial clock: no flights for this selection");
            this.svg.append("text").attr("x", W / 2).attr("y", H / 2).attr("text-anchor", "middle").attr("fill", c.muted.value.value)
                .style("font-size", `${px * 1.2}px`).text("No flights for this selection");
            this.chip();
            return;
        }
        const two = this.series.length === 2;
        const head = two ? 0 : px * 2.2;
        const foot = px * 3.4;
        const top = head + (two ? px * 5.2 : px * 0.6);
        const avail = { w: two ? W / 2 : W, h: H - top - foot };
        const R = Math.max(30, Math.min(avail.w, avail.h) / 2 - px * (two ? 2.8 : 2.2));
        const r0 = R * 0.3;
        const centres = two ? [{ x: W * 0.25, y: top + avail.h / 2 }, { x: W * 0.75, y: top + avail.h / 2 }]
            : [{ x: W / 2, y: top + avail.h / 2 }];
        const fmax = Math.max(1, ...this.hours.flatMap(x => x.dep));
        if (!two) {
            this.summary(px, this.series[0]);
        }
        const dials: G[] = [];
        this.series.forEach((ser, k) => {
            const g = this.svg.append("g").classed("rc-dial", true).attr("transform", `translate(${centres[k].x},${centres[k].y})`);
            dials.push(g);
            if (two) {
                this.dialTitle(g, ser, k, R, px);
            }
            this.dial(g, k, r0, R - r0, fmax, px, opening && !two);
        });
        this.legend(px, H);
        this.chip();
        const label = this.series.map(ser => `${ser.name ? ser.name + ": " : ""}busiest hour ${long(ser.busiest)}` +
            (ser.worst != null ? `, longest delays at ${long(ser.worst)}` : "")).join("; ");
        this.svg.attr("aria-label", `Radial clock of departures by hour. ${label}.`);
        if (opening) {
            if (two) {
                this.split(dials, centres, W);
            } else {
                this.sweep(r0, R - r0, fmax, centres[0]);
            }
        } else {
            this.phase = "done";
            this.pulse(false);
        }
    }

    private summary(px: number, ser: Series): void {
        const c = this.s.colors;
        const t = this.svg.append("text").attr("x", px).attr("y", px * 1.4).style("font-size", `${px * 1.1}px`).attr("fill", c.text.value.value);
        t.append("tspan").text("Busiest hour ");
        t.append("tspan").attr("font-weight", 600).text(long(ser.busiest));
        if (ser.worst != null) {
            const d = this.hours.find(x => x.hour === ser.worst).delay[0];
            t.append("tspan").text("  ·  Longest delays ");
            t.append("tspan").attr("font-weight", 600).attr("fill", c.accent.value.value).text(`${long(ser.worst)}, ${this.fDelay.format(d)} min`);
        }
    }

    private dialTitle(g: G, ser: Series, k: number, R: number, px: number): void {
        const c = this.s.colors;
        g.append("text").attr("y", -R - px * 4.9).attr("text-anchor", "middle").attr("font-weight", 600)
            .style("font-size", `${px * 1.35}px`).attr("fill", c.text.value.value).text(ser.name || `Dial ${k + 1}`);
        const t = g.append("text").attr("y", -R - px * 3.3).attr("text-anchor", "middle").style("font-size", `${px}px`).attr("fill", c.muted.value.value);
        t.append("tspan").text(`busiest ${long(ser.busiest)}`);
        if (ser.worst != null) {
            const d = this.hours.find(x => x.hour === ser.worst).delay[k];
            t.append("tspan").text(" · ");
            t.append("tspan").attr("font-weight", 600).attr("fill", c.accent.value.value).text(`worst ${long(ser.worst)}, ${this.fDelay.format(d)} min`);
        }
    }

    private dial(g: G, k: number, r0: number, rl: number, fmax: number, px: number, growing: boolean): void {
        const c = this.s.colors;
        const outer = r0 + rl;
        g.append("circle").attr("r", outer + 8).attr("fill", "none").attr("stroke", c.grid.value.value);
        [0.25, 0.5, 0.75].forEach(f => g.append("circle").attr("r", r0 + rl * f).attr("fill", "none")
            .attr("stroke", c.grid.value.value).attr("stroke-dasharray", "2 4"));
        const arc = d3arc<{ a0: number; a1: number; r: number }>().innerRadius(r0).outerRadius(d => d.r)
            .startAngle(d => d.a0).endAngle(d => d.a1).padAngle(0.012).cornerRadius(2);
        const any = this.picked.size > 0;
        const slices = g.append("g").classed("rc-slices", true);
        this.hours.forEach((x, i) => {
            const r = r0 + rl * x.dep[k] / fmax;
            const d = { a0: ang(x.hour - 0.5), a1: ang(x.hour + 0.5), r };
            const on = this.picked.has(x.hour);
            const p = slices.append("path").datum(d).classed("rc-slice", true)
                .attr("d", arc({ ...d, r: growing ? r0 + 0.01 : r }))
                .attr("data-hour", x.hour).attr("data-r", r)
                .attr("fill", this.colourOf(x.delay[k]))
                .attr("opacity", any && !on ? 0.28 : 1)
                .attr("stroke", on ? c.text.value.value : "none").attr("stroke-width", on ? 2.5 : 0)
                .attr("tabindex", k === 0 ? 0 : -1).attr("role", "button")
                .attr("aria-pressed", on ? "true" : "false")
                .attr("aria-label", `${x.label}: ${this.fDep.format(x.dep[k])} departures, average delay ` +
                    `${x.delay[k] == null ? "none" : this.fDelay.format(x.delay[k]) + " minutes"}`);
            if (!x.dep[k]) {
                p.attr("visibility", "hidden");
            }
            p.on("click", (e: MouseEvent) => { e.stopPropagation(); this.pick(x.hour, e.ctrlKey || e.metaKey); })
                .on("keydown", (e: KeyboardEvent) => this.key(e, i))
                .on("mousemove", (e: MouseEvent) => this.tip(e, x, k, true))
                .on("mouseleave", () => this.host.tooltipService.hide({ immediately: false, isTouchEvent: false }));
        });
        // the busiest hour's outer ring (pulses after the opening)
        const ser = this.series[k];
        if (ser.busiest >= 0) {
            const rb = r0 + rl * this.hours.find(x => x.hour === ser.busiest).dep[k] / fmax + 5;
            const ring = d3arc<unknown>().innerRadius(rb).outerRadius(rb + 3)
                .startAngle(ang(ser.busiest - 0.5)).endAngle(ang(ser.busiest + 0.5)).cornerRadius(1.5);
            g.append("path").classed("rc-busiest", true).attr("d", ring(null)).attr("fill", c.text.value.value)
                .attr("opacity", growing ? 0 : 1);
        }
        for (let h = 0; h < HOURS; h++) {
            const a = ang(h), rr = outer + px * 1.6, big = h % 6 === 0;
            g.append("text").attr("x", Math.sin(a) * rr).attr("y", -Math.cos(a) * rr).attr("dy", "0.35em")
                .attr("text-anchor", "middle").attr("font-weight", big ? 600 : 400)
                .style("font-size", `${big ? px * 1.05 : px}px`).attr("fill", big ? c.text.value.value : c.muted.value.value)
                .attr("aria-hidden", "true").text(short(h));
        }
        g.append("circle").attr("r", r0 - 6).attr("fill", c.hub.value.value).attr("stroke", c.grid.value.value);
        const two = this.series.length === 2;
        const big = two ? (ser.name.split(" ")[0] || "") : long(ser.busiest);
        const small = two ? `${this.fDep.format(ser.total)} flights` : "busiest hour";
        g.append("text").attr("text-anchor", "middle").attr("y", -2).attr("font-weight", 600).style("font-size", `${px * 1.6}px`)
            .attr("fill", c.text.value.value).text(big);
        g.append("text").attr("text-anchor", "middle").attr("y", px * 1.4).style("font-size", `${px}px`)
            .attr("fill", c.muted.value.value).text(small);
    }

    private legend(px: number, H: number): void {
        const c = this.s.colors, steps = this.steps(), bins = this.bins();
        const g = this.svg.append("g").attr("transform", `translate(${px},${H - px * 2.6})`).attr("aria-hidden", "true");
        g.append("text").attr("y", -px * 0.6).style("font-size", `${px}px`).attr("fill", c.muted.value.value).text("Average departure delay, minutes");
        const w = px * 3.6;
        steps.forEach((col, i) => {
            g.append("rect").attr("x", i * (w + 4)).attr("width", w).attr("height", px * 0.8).attr("rx", 2).attr("fill", col);
            const lab = i === 0 ? `under ${bins[1]}` : i === 5 ? `${bins[5]}+` : `${bins[i]}-${bins[i + 1]}`;
            g.append("text").attr("x", i * (w + 4) + w / 2).attr("y", px * 2.1).attr("text-anchor", "middle")
                .style("font-size", `${px}px`).attr("fill", c.muted.value.value).text(lab);
        });
        const W = Number(this.svg.attr("width"));
        this.svg.append("text").attr("x", W - px).attr("y", H - px * 0.8).attr("text-anchor", "end").style("font-size", `${px}px`)
            .attr("fill", c.muted.value.value).text("Slice length = departures");
    }

    // ------------------------------------------------------------------ motion
    /** The clock hand sweeps the day; each slice grows as the hand passes it; then the busiest hour pulses. */
    private sweep(r0: number, rl: number, fmax: number, at: { x: number; y: number }): void {
        const dur = this.s.motion.speed.value, c = this.s.colors;
        const arc = d3arc<{ a0: number; a1: number; r: number }>().innerRadius(r0).outerRadius(d => d.r)
            .startAngle(d => d.a0).endAngle(d => d.a1).padAngle(0.012).cornerRadius(2);
        const g = this.svg.select<SVGGElement>(".rc-dial");
        const hand = g.append("line").classed("rc-hand", true).attr("stroke", c.text.value.value).attr("stroke-width", 2.5)
            .attr("stroke-linecap", "round").attr("x1", 0).attr("y1", 0);
        const hub = g.append("circle").attr("r", 5).attr("fill", c.text.value.value);
        const slices = g.selectAll<SVGPathElement, { a0: number; a1: number; r: number }>(".rc-slice");
        const t0 = performance.now();
        this.phase = "sweep";
        const ease = (t: number) => 1 - Math.pow(1 - t, 3);
        const frame = (now: number) => {
            const t = Math.min(1, (now - t0) / dur), hourHand = t * HOURS;
            slices.attr("d", function (d) {
                const h = Number(this.getAttribute("data-hour"));
                const grow = ease(Math.max(0, Math.min(1, (hourHand - h) * 1.2)));
                return arc({ ...d, r: r0 + (d.r - r0) * grow + 0.01 });
            });
            const a = ang(hourHand - 0.5), rr = r0 + rl + 10;   // the hand starts at the edge of 12a's slice
            hand.attr("x2", Math.sin(a) * rr).attr("y2", -Math.cos(a) * rr);
            if (t < 1) {
                this.raf = window.requestAnimationFrame(frame);
            } else {
                this.raf = 0;
                hand.remove();
                hub.remove();
                this.phase = "done";
                this.pulse(true);
            }
        };
        this.raf = window.requestAnimationFrame(frame);
        void at; void fmax;
    }

    /** Two dials open as one: both start at the centre and slide apart, the second fading in. */
    private split(dials: G[], centres: Array<{ x: number; y: number }>, W: number): void {
        const dur = Math.min(1600, this.s.motion.speed.value), t0 = performance.now(), mid = W / 2;
        this.phase = "split";
        const ease = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
        const frame = (now: number) => {
            const t = Math.min(1, (now - t0) / dur), e = ease(t);
            dials.forEach((g, k) => {
                const x = mid + (centres[k].x - mid) * e;
                g.attr("transform", `translate(${x},${centres[k].y}) scale(${0.85 + 0.15 * e})`)
                    .attr("opacity", k === 0 ? 1 : Math.min(1, 0.2 + e));
            });
            if (t < 1) {
                this.raf = window.requestAnimationFrame(frame);
            } else {
                this.raf = 0;
                this.phase = "done";
                this.pulse(true);
            }
        };
        this.raf = window.requestAnimationFrame(frame);
    }

    /** The busiest hour's ring: shown, and with motion on, three gentle pulses. */
    private pulse(play: boolean): void {
        const ring = this.svg.selectAll<SVGPathElement, unknown>(".rc-busiest").attr("opacity", 1);
        if (!play || !this.s.motion.pulse.value || !this.motionOn()) {
            return;
        }
        const t0 = performance.now(), dur = 2400;
        this.phase = "pulse";
        const frame = (now: number) => {
            const t = Math.min(1, (now - t0) / dur);
            ring.attr("opacity", 0.55 + 0.45 * Math.cos(t * 3 * 2 * Math.PI));
            if (t < 1) {
                this.raf = window.requestAnimationFrame(frame);
            } else {
                this.raf = 0;
                ring.attr("opacity", 1);
                this.phase = "done";
            }
        };
        this.raf = window.requestAnimationFrame(frame);
    }

    // ------------------------------------------------------------------ interaction
    private pick(hour: number | null, add = false): void {
        if (this.host.hostCapabilities?.allowInteractions === false) {
            return;
        }
        if (hour == null) {
            this.picked.clear();
        } else if (this.picked.has(hour)) {
            this.picked.delete(hour);
        } else {
            if (!add) {
                this.picked.clear();
            }
            this.picked.add(hour);
        }
        const mode = String(this.s.interaction.clickMode.value.value);
        if (mode === "crossFilter") {
            const ids = this.hours.filter(x => this.picked.has(x.hour)).map(x => x.id);
            if (ids.length) {
                void this.sel.select(ids, false);
            } else {
                void this.sel.clear();
            }
        } else {
            applyFilter(this.host, targetOf(columnOf(this.dv, "Hour")), [...this.picked]);
        }
        this.draw(false);
    }

    private key(e: KeyboardEvent, i: number): void {
        const all = this.svg.selectAll<SVGPathElement, unknown>(".rc-dial:first-of-type .rc-slice").nodes();
        if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            this.pick(this.hours[i].hour, e.ctrlKey);
            const again = this.svg.selectAll<SVGPathElement, unknown>(".rc-dial:first-of-type .rc-slice").nodes()[i];
            if (again) {
                again.focus();
            }
        } else if (e.key === "ArrowRight" || e.key === "ArrowDown" || e.key === "ArrowLeft" || e.key === "ArrowUp") {
            e.preventDefault();
            const d = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : -1;
            const next = all[(i + d + all.length) % all.length];
            if (next) {
                next.focus();
            }
        } else if (e.key === "Escape") {
            this.pick(null);
        }
    }

    private tip(e: MouseEvent, x: Hour, k: number, move: boolean): void {
        if (!this.s.interaction.tooltips.value) {
            return;
        }
        const dataItems = [
            { displayName: "Hour", value: x.label },
            { displayName: "Departures", value: this.fDep.format(x.dep[k]) },
            { displayName: "Average delay", value: x.delay[k] == null ? "none" : `${this.fDelay.format(x.delay[k])} min` }
        ];
        const args = { coordinates: [e.clientX, e.clientY], isTouchEvent: false, dataItems, identities: [x.id] };
        if (move) {
            this.host.tooltipService.show(args);
        }
    }

    /** "7 PM selected · Clear" at the top right while hours are picked. */
    private chip(): void {
        const el = select(this.chipEl);
        el.selectAll("*").remove();
        if (!this.picked.size) {
            el.style("display", "none");
            return;
        }
        const names = this.hours.filter(x => this.picked.has(x.hour)).map(x => x.label);
        const c = this.s.colors;
        el.style("display", "flex").style("color", c.text.value.value).style("border-color", c.text.value.value)
            .attr("role", "status");
        el.append("span").classed("rc-chip-label", true)
            .text(`${names.length > 2 ? `${names.length} hours` : names.join(", ")} selected`);
        el.append("span").attr("aria-hidden", "true").text("·");
        el.append("button").classed("rc-chip-clear", true).attr("type", "button").style("color", c.text.value.value)
            .text("Clear").on("click", (e: MouseEvent) => { e.stopPropagation(); this.pick(null); });
    }
}
