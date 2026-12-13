"use strict";

const assert = require("node:assert/strict");
const page = require("node:fs").readFileSync("index.html", "utf8");
global.RenderRescue = require("../engine.js");

// Only the form and history interactions used by app.js need a DOM here.
const elements = {};
function element() {
  return {
    children: [],
    dataset: {},
    append(...items) { this.children.push(...items); },
    replaceChildren() { this.children = []; },
    scrollIntoView() {},
    reportValidity() {
      return (this.min == null || this.value >= this.min) &&
        (this.max == null || this.value <= this.max);
    },
    get valueAsNumber() { return Number(this.value); },
  };
}
const field = (id) => elements[id] ??= element();
for (const [tag] of page.matchAll(/<input\b[^>]*>/g)) {
  const [, id] = tag.match(/\bid="([^"]+)"/);
  field(id).type = tag.match(/\btype="([^"]+)"/)?.[1];
  const max = tag.match(/\bmax="(\d+)"/);
  if (max) field(id).max = Number(max[1]);
  const min = tag.match(/\bmin="(\d+)"/);
  if (min) field(id).min = Number(min[1]);
}
global.document = { createElement: element, getElementById: field };
global.window = { addEventListener() {} };
const saved = new Map();
global.localStorage = {
  getItem: (key) => saved.get(key) ?? null,
  setItem: (key, value) => saved.set(key, value),
  removeItem: (key) => saved.delete(key),
};
const settings = { width: 256, height: 128, spatial: 4, temporal: 8,
  tiles: 2, renderer: "lumen", vram: 16, gpu: "high_end" };
saved.set("renderrescue-history", JSON.stringify([{ settings, summary: "Washed out" }]));
require("../app.js");

const history = field("history");
history.children[0].children[1].onclick();
for (const [id, value] of Object.entries(settings)) assert.equal(field(id).value, value);
assert.match(field("cvars").textContent, /did not save symptoms/);
assert.doesNotMatch(field("cvars").textContent, /Color Output/);

field("clear-form").onclick();
field("log").value = "Path Tracer spp=512";
field("log").oninput();
field("run").onclick();
assert.equal(history.children.length, 2);
assert.match(field("cvars").textContent, /SPP alone is a spatial estimate/);
const current = JSON.parse(saved.get("renderrescue-history-" + RenderRescue.VERSION));
assert.equal(current[0].settings.spatial_samples, 512);
field("clear-history").onclick();
assert.equal(saved.size, 0);
assert.equal(history.children.length, 0);
