"use strict";

const $ = (id) => document.getElementById(id);
const { VERSION, DEFAULTS, CASES, parse_fields, run_case } = RenderRescue;
const fields = {
  width: "width",
  height: "height",
  spatial: "spatial_samples",
  temporal: "temporal_samples",
  tiles: "tile_count",
  renderer: "renderer",
  vram: "vram_available_gb",
  gpu: "gpu_tier",
  complexity: "scene_complexity",
};
const historyKey = "renderrescue-history-" + VERSION;
const legacyKey = "renderrescue-history";
const manual = new Set();
let replay = null;

function element(tag, text, className = "") {
  const el = document.createElement(tag);
  el.textContent = text;
  el.className = className;
  return el;
}

function fill(settings) {
  for (const [id, key] of Object.entries(fields)) $(id).value = settings[key];
}

function invalidate() {
  $("result").hidden = true;
  $("parse-note").textContent = "";
}

function editLog(event) {
  // A replay has no private log to reparse; keep its inputs as form values.
  if (event && replay && !replay.preset) {
    for (const key of Object.values(fields)) manual.add(key);
  }
  replay = null;
  const { values } = parse_fields($("log").value);
  for (const [id, key] of Object.entries(fields)) {
    if (key in values) manual.delete(key);
    if (!manual.has(key)) $(id).value = values[key] ?? DEFAULTS[key];
  }
  invalidate();
}

for (const [id, key] of Object.entries(fields)) {
  $(id).oninput = () => {
    manual.add(key);
    invalidate();
  };
}
$("log").oninput = editLog;

function estimateText(e) {
  return e.sec_per_frame.toFixed(1) + "s · " + e.vram_gb.toFixed(1) + "GB";
}

function shotText(shot) {
  return (
    "10s at 24fps = 240 frames. Estimated hours: " +
    shot.before_hours.toFixed(1) +
    " → " +
    shot.after_hours.toFixed(1) +
    "."
  );
}

function verdict(d) {
  const top = d.issues[0];
  return top.severity.toUpperCase() + ": " + top.title;
}

function render(d) {
  const s = d.settings;
  const after = d.after_settings;
  $("summary").className = d.issues[0].severity;
  $("summary").textContent =
    verdict(d) + " · " + s.vram_available_gb + " GB available";
  $("before").textContent = estimateText(d.before);
  $("after").textContent = estimateText(d.after);
  $("shot").textContent = shotText(d.shot_conversion) + " " + d.disclaimer;
  $("params").replaceChildren();
  for (const [label, key, why] of [
    ["Spatial samples", "spatial_samples", "Preview cost vs. image noise"],
    ["Temporal samples", "temporal_samples", "Motion and accumulation"],
    ["MRQ Tile Count (per side)", "tile_count", "N × N total tiles"],
    ["Scene complexity", "scene_complexity", "Base memory and time"],
    ["GPU tier", "gpu_tier", "Time estimate only"],
  ]) {
    const row = document.createElement("tr");
    for (const v of [
      label,
      s[key],
      after[key],
      s[key] === after[key] ? "Unchanged" : why,
    ]) {
      row.append(element("td", v));
    }
    $("params").append(row);
  }
  $("issues").replaceChildren();
  for (const i of d.issues) {
    const item = element("div", "", "issue " + i.severity);
    item.append(
      element("span", i.severity, "sev"),
      element("b", i.title),
      element("p", i.evidence),
      element("span", i.fix, "muted"),
    );
    $("issues").append(item);
  }
  $("cvars").textContent = d.copy_text;
  $("copy").disabled = !d.after.fits_in_vram;
  $("copy").textContent = d.after.fits_in_vram
    ? "Copy test checklist"
    : "Copy disabled · still over budget";
  $("copied").textContent = "";
  $("result").hidden = false;
  $("result").scrollIntoView({ block: "start" });
}

function diagnose(save = true) {
  const overrides = {};
  for (const [id, key] of Object.entries(fields)) {
    const input = $(id);
    if (!input.reportValidity()) return;
    overrides[key] =
      input.type === "number" ? input.valueAsNumber : input.value;
  }
  const text = $("log").value;
  const d = replay
    ? RenderRescue.diagnose_values(
        { ...overrides, symptoms: replay.signals },
        replay,
      )
    : run_case(text, {}, overrides);
  const names = (keys) =>
    keys.map((k) => k.replaceAll("_", " ")).join(", ") || "none";
  const parsed = Object.keys(d.parsed_from_text);
  const edited = [
    ...new Set(
      [...manual].map((key) =>
        ["width", "height"].includes(key) ? "resolution" : key,
      ),
    ),
  ];
  $("parse-note").textContent =
    "Parsed from text: " +
    names(parsed.filter((k) => !edited.includes(k))) +
    ". Form / defaults: " +
    names([...new Set(d.defaulted_fields.concat(edited))]) +
    ".";
  render(d);
  if (save) {
    const source = replay || parse_fields(text);
    const item = {
      at: new Date().toLocaleString(),
      settings: d.settings,
      manual: [...manual],
      summary: verdict(d),
      found: source.found,
      signals: d.signals,
      warnings: source.warnings,
      preset: Object.keys(CASES).find((key) => CASES[key][2] === text),
    };
    // Other tabs sync via storage events; disk may lack recent in-memory runs.
    runs = [item, ...runs].slice(0, 5);
    persist();
  }
}

function loadCase(key) {
  manual.clear();
  $("log").value = CASES[key][2];
  editLog();
  diagnose();
}

function restore(item) {
  manual.clear();
  for (const key of item.manual ?? []) manual.add(key);
  replay = item;
  fill(item.settings);
  const labels = {
    oom: "Out of video memory",
    crash: "Render crashed",
    gpu_fault: "GPU crashed",
    texture_pool: "Texture pool over budget",
    washed_out: "Washed out",
    noise: "Noisy",
    flicker: "Flicker",
    slow: "Very slow",
  };
  $("log").value =
    CASES[item.preset]?.[2] ??
    item.signals.map((key) => labels[key]).join(", ");
  diagnose(false);
}

function legacyRuns() {
  // The previous standalone page saved short form keys but no symptoms.
  return readHistory(legacyKey, []).filter((item) => item?.settings).map((item) => {
    const values = {};
    for (const [id, key] of Object.entries(fields)) {
      const value = item.settings[id];
      if (typeof value === typeof DEFAULTS[key]) values[key] = value;
    }
    const settings = run_case("", values, {}).settings;
    const warnings = [
      "Earlier versions did not save symptoms. Enter them again before relying on this diagnosis.",
    ];
    for (const [key, value] of Object.entries(values)) {
      if (settings[key] !== value) {
        warnings.push(`Earlier ${key}: ${value} is unsupported; using ${settings[key]}.`);
      }
    }
    return {
      at: item.at,
      summary: "Earlier version · settings only · " + (item.summary || ""),
      settings,
      found: {},
      signals: [],
      warnings,
    };
  });
}

function drawHistory() {
  const history = runs.concat(legacyRuns());
  $("history-empty").hidden = history.length !== 0;
  $("history").replaceChildren();
  history.forEach((item, i) => {
    const row = element("div", "", "history-item");
    const info = document.createElement("div");
    const s = item.settings;
    info.append(
      element("b", item.summary),
      element(
        "small",
        item.at + " · " + s.width + "×" + s.height + " · " + s.renderer,
      ),
    );
    const button = element("button", "Replay", "secondary");
    button.dataset.replay = i;
    button.onclick = () => restore(item);
    row.append(info, button);
    $("history").append(row);
  });
}

function persist() {
  try {
    if (runs.length) localStorage.setItem(historyKey, JSON.stringify(runs));
    else {
      localStorage.removeItem(historyKey);
      localStorage.removeItem(legacyKey);
    }
  } catch {
    $("history-note").textContent =
      "Storage unavailable. History lasts only until reload.";
  }
  drawHistory();
}

function readHistory(key, fallback) {
  try {
    const saved = JSON.parse(localStorage.getItem(key));
    return Array.isArray(saved) ? saved.slice(0, 5) : [];
  } catch {
    return fallback;
  }
}

let runs = readHistory(historyKey, []);
window.addEventListener("storage", (event) => {
  if (event.key === historyKey || event.key === null) {
    runs = readHistory(historyKey, runs);
    drawHistory();
  } else if (event.key === legacyKey) {
    drawHistory();
  }
});
drawHistory();

$("clear-history").onclick = () => {
  runs = [];
  persist();
};
$("clear-form").onclick = () => {
  manual.clear();
  $("log").value = "";
  editLog();
};
$("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText($("cvars").textContent);
    $("copied").textContent = "Copied";
  } catch {
    $("copied").textContent = "Select and copy the text above manually.";
  }
};
$("run").onclick = () => diagnose();
$("demo").onclick = () => loadCase("mrq_4k_oom");
$("version").textContent = VERSION;
for (const [key, [title, detail]] of Object.entries(CASES)) {
  const button = element("button", "", "preset");
  button.append(element("b", title), element("span", detail));
  button.onclick = () => loadCase(key);
  $("presets").append(button);
}
const exampleText = CASES.mrq_4k_oom[2];
const example = run_case(exampleText, {}, {});
$("example-settings").textContent = exampleText;
$("example-estimate").textContent =
  estimateText(example.before) +
  " → " +
  estimateText(example.after) +
  " per frame. " +
  shotText(example.shot_conversion);
$("example-verdict").textContent =
  verdict(example) + ". " + example.issues[0].fix;
$("example-verdict").className = example.issues[0].severity;
for (const id of Object.keys(fields)) $(id).required = true;
fill(DEFAULTS);
