/*
 *  Radial clock: formatting pane. Every colour and motion setting lives here; the six delay steps default to the
 *  light-glass clock scale (OKLCH steps, each 3:1+ on white) and the report sets them from tokens.
 */
import powerbi from "powerbi-visuals-api";
import { formattingSettings } from "powerbi-visuals-utils-formattingmodel";

import ValidatorType = powerbi.visuals.ValidatorType;
import Card = formattingSettings.SimpleCard;
import Model = formattingSettings.Model;

const items = (values: string[], labels: string[]) => values.map((v, i) => ({ value: v, displayName: labels[i] }));
const color = (name: string, displayName: string, value: string) => new formattingSettings.ColorPicker({ name, displayName, value: { value } });

export const STEP_DEFAULTS = ["#2863AB", "#3A77B8", "#528BC0", "#A57700", "#BB5D00", "#AF2C22"];

export class ScaleCard extends Card {
    step1 = color("step1", "Delay step 1", STEP_DEFAULTS[0]);
    step2 = color("step2", "Delay step 2", STEP_DEFAULTS[1]);
    step3 = color("step3", "Delay step 3", STEP_DEFAULTS[2]);
    step4 = color("step4", "Delay step 4", STEP_DEFAULTS[3]);
    step5 = color("step5", "Delay step 5", STEP_DEFAULTS[4]);
    step6 = color("step6", "Delay step 6", STEP_DEFAULTS[5]);
    bins = new formattingSettings.TextInput({ name: "bins", displayName: "Step lower edges (minutes)", value: "0,5,10,15,25,35", placeholder: "0,5,10,15,25,35" });
    name = "scale";
    displayName = "Delay colours";
    slices = [this.step1, this.step2, this.step3, this.step4, this.step5, this.step6, this.bins];
}

export class ClockColors extends Card {
    text = color("text", "Text", "#0F2340");
    muted = color("muted", "Muted text", "#425874");
    accent = color("accent", "Accent text (delays)", "#9C5512");
    grid = color("grid", "Rings", "#C9D7E6");
    hub = color("hub", "Centre", "#FFFFFF");
    name = "colors";
    displayName = "Colours";
    slices = [this.text, this.muted, this.accent, this.grid, this.hub];
}

export class ClockFonts extends Card {
    family = new formattingSettings.FontPicker({ name: "family", displayName: "Font", value: "'Segoe UI', sans-serif" });
    size = new formattingSettings.NumUpDown({
        name: "size", displayName: "Text size (pt)", value: 10.5,
        options: { minValue: { value: 10, type: ValidatorType.Min }, maxValue: { value: 24, type: ValidatorType.Max } }
    });
    name = "fonts";
    displayName = "Text";
    slices = [this.family, this.size];
}

export class ClockMotion extends Card {
    animate = new formattingSettings.ToggleSwitch({ name: "animate", displayName: "Animate on load", value: true });
    intro = new formattingSettings.ItemDropdown({
        name: "intro", displayName: "Opening", items: items(["sweep", "split"], ["Clock hand sweeps the day", "One dial splits into two"]),
        value: { value: "sweep", displayName: "Clock hand sweeps the day" }
    });
    speed = new formattingSettings.Slider({
        name: "speed", displayName: "Opening (ms)", value: 4000,
        options: { minValue: { value: 500, type: ValidatorType.Min }, maxValue: { value: 8000, type: ValidatorType.Max } }
    });
    pulse = new formattingSettings.ToggleSwitch({ name: "pulse", displayName: "Pulse the busiest hour", value: true });
    reduceMotion = new formattingSettings.ToggleSwitch({ name: "reduceMotion", displayName: "Reduce motion", value: false });
    name = "motion";
    displayName = "Motion";
    slices = [this.animate, this.intro, this.speed, this.pulse, this.reduceMotion];
}

export class ClockInteraction extends Card {
    tooltips = new formattingSettings.ToggleSwitch({ name: "tooltips", displayName: "Tooltips", value: true });
    clickMode = new formattingSettings.ItemDropdown({
        name: "clickMode", displayName: "Clicks",
        items: items(["filter", "crossFilter"], ["Filter the page", "Cross-highlight this page"]),
        value: { value: "filter", displayName: "Filter the page" }
    });
    minShare = new formattingSettings.NumUpDown({ name: "minShare", displayName: "Busy hour: share of departures (%)", value: 2 });
    name = "interaction";
    displayName = "Interaction";
    slices = [this.tooltips, this.clickMode, this.minShare];
}

export class ClockSettings extends Model {
    scale = new ScaleCard();
    colors = new ClockColors();
    fonts = new ClockFonts();
    motion = new ClockMotion();
    interaction = new ClockInteraction();
    cards = [this.scale, this.colors, this.fonts, this.motion, this.interaction];
}
