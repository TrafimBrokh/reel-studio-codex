// Run the actual website script with a Russian browser preference and no network.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const code = fs.readFileSync(path.join(__dirname, "../../site/studio.js"), "utf8");

function openPage(search) {
  const elements = new Map();
  function find(selector) {
    if (!elements.has(selector)) {
      elements.set(selector, {
        querySelector: find, paused: true, pause() {}, addEventListener() {},
        setAttribute(name, val) { this[name] = val; }, style: {}
      });
    }
    return elements.get(selector);
  }
  const doc = {
    documentElement: {}, addEventListener() {}, querySelector: find,
    querySelectorAll: s => s === "[data-guide]" ? [find("guide")] : []
  };
  const location = {search, hash: "#gallery", protocol: "https:"};
  const history = {replaceState(_state, _title, url) { location.url = url; }};
  vm.runInNewContext(code, {
    document: doc, navigator: {language: "ru-RU"}, window: {}, location, history,
    URLSearchParams, matchMedia: () => ({matches: true, addEventListener() {}})
  });
  return {doc, button: find("#lang"), guide: find("guide"), location};
}

for (const search of ["", "?lang=en", "?lang=fr", "?from=profile"]) {
  const {doc, button, guide, location} = openPage(search);
  assert.equal(doc.documentElement.lang, "en");
  assert.equal(button["aria-label"], "Switch to Russian");
  assert.match(guide.href, /#readme$/);
  button.onclick();
  assert.equal(doc.documentElement.lang, "ru");
  assert.equal(button["aria-label"], "Переключить на английский");
  assert.match(guide.href, /README\.ru\.md$/);
  assert.match(location.url, /lang=ru#gallery$/);
  button.onclick();
  assert.equal(doc.documentElement.lang, "en");
  assert.match(location.url, /lang=en#gallery$/);
  if (search.includes("from")) assert.match(location.url, /from=profile/);
}
assert.equal(openPage("?lang=ru").doc.documentElement.lang, "ru");
