// Run after smoke_test.py generates response.json: node test_plot_adapter.js
const assert = require("node:assert/strict");
const fs = require("node:fs");
const {toPlot} = require("./plot_adapter.js");
const R = JSON.parse(fs.readFileSync("response.json", "utf8"));
const charts = R.charts.map(c => toPlot(R, c));
assert.equal(charts.length, 15);
assert.equal(charts[0].cells.length, 7);
assert.equal(charts[0].cells[0].length, 48);
assert.equal(charts[0].missingMask.flat().filter(Boolean).length, 24);
assert.equal(charts[1].series.length, 3);
assert.equal(charts[1].x.length, 48);
assert.equal(charts[2].series.length, 7);
assert.equal(charts[2].x.length, 24);
assert.equal(charts[8].source, R.environment.forecast.source);
assert.equal(charts[14].panels.length, 7);
console.log("PASS: all 15 chart adapters and representative shape / missing-data checks.");
