const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");
const source = readFileSync(join(__dirname, "../../static/game/navigation.js"), "utf8");

function page({ responses = [] } = {}) {
  const listeners = new Map(), requests = [], redirects = [];
  const main = { inert: false, setAttribute() {}, removeAttribute() {} };
  class Form {
    constructor(attributes = {}, fields = []) { this.attributes = attributes; this.fields = fields; }
    getAttribute(name) { return this.attributes[name] ?? null; }
  }
  const location = new URL("https://lumen.test/echos/");
  location.assign = url => redirects.push(url);
  const document = {
    baseURI: location.href,
    getElementById: id => id === "main" ? main : null,
    addEventListener: (name, callback) => listeners.set(name, callback),
  };
  const fetch = async (url, options) => {
    requests.push({ url, options });
    // A failed response exercises safe GET fallback, never replaying a mutation.
    return responses.shift() || { ok: false, headers: { get: () => null } };
  };
  runInNewContext(source, {
    document, location, URL, URLSearchParams, HTMLFormElement: Form,
    FormData: class { constructor(form, submitter) {
      return [...form.fields, ...(submitter?.fields || [])];
    } },
    window: { fetch, AbortController, history: { pushState() {} }, addEventListener() {} },
    fetch, AbortController, setTimeout, clearTimeout,
  });
  return { Form, requests, redirects, main,
    submit(form, submitter) {
      const event = { target: form, submitter, preventDefault() { this.defaultPrevented = true; } };
      listeners.get("submit")(event); return event;
    },
    click(href) {
      const event = { button: 0, target: { closest: () => ({
        getAttribute: () => href, hasAttribute: () => false,
      }) }, preventDefault() { this.defaultPrevented = true; } };
      listeners.get("click")(event); return event;
    },
  };
}

const settled = () => new Promise(resolve => setImmediate(resolve));

test("named action, method, target and enctype controls cannot shadow submission attributes", async () => {
  const ui = page();
  const form = new ui.Form({ action: "/echos/7/reaction/", method: "post" }, [["action", "set"], ["kind", "bravo"]]);
  for (const name of ["action", "method", "target", "enctype"]) form[name] = { value: "named input" };
  assert.equal(ui.submit(form).defaultPrevented, true);
  await settled();
  assert.equal(ui.requests[0].url, "https://lumen.test/echos/7/reaction/");
  assert.equal(ui.requests[0].options.method, "POST");
  assert.equal(ui.requests[0].options.body.get("action"), "set");
  assert.deepEqual(ui.redirects, ["https://lumen.test/echos/"]);
  assert.equal(ui.main.inert, false);
});

test("a missing action submits to the current page and a relative action uses the document base", async () => {
  for (const [attributes, expected] of [
    [{ method: "post" }, "https://lumen.test/echos/"],
    [{ action: "7/reaction/", method: "post" }, "https://lumen.test/echos/7/reaction/"],
  ]) {
    const ui = page(); ui.submit(new ui.Form(attributes)); await settled();
    assert.equal(ui.requests[0].url, expected);
  }
});

test("submitter overrides and its name/value are included in the request", async () => {
  const ui = page();
  const submitter = { fields: [["choice", "bravo"]], getAttribute: name => ({ formaction: "/echos/8/reaction/", formmethod: "post" })[name] ?? null };
  ui.submit(new ui.Form({ action: "/echos/", method: "get" }), submitter); await settled();
  assert.equal(ui.requests[0].url, "https://lumen.test/echos/8/reaction/");
  assert.equal(ui.requests[0].options.method, "POST");
  assert.equal(ui.requests[0].options.body.get("choice"), "bravo");
});

test("external, multipart, targeted and dialog forms retain native submission", () => {
  for (const attributes of [
    { action: "https://other.test/" }, { enctype: "multipart/form-data" },
    { target: "_blank" }, { method: "dialog" },
  ]) {
    const ui = page();
    assert.equal(ui.submit(new ui.Form(attributes)).defaultPrevented, undefined);
    assert.equal(ui.requests.length, 0);
  }
});

test("invalid links and form URLs never throw a browser JavaScript error", () => {
  const ui = page();
  assert.doesNotThrow(() => ui.submit(new ui.Form({ action: "http://[" })));
  assert.doesNotThrow(() => ui.click("http://["));
  assert.equal(ui.requests.length, 0);
});

test("an enhanced POST redirect follows with GET and retains the server fragment", async () => {
  const ui = page({ responses: [
    { ok: true, headers: { get: name => name === "X-Lumen-Redirect" ? "/echos/?page=1#echo-7" : null } },
  ] });
  ui.submit(new ui.Form({ action: "/echos/7/reaction/", method: "post" }));
  await settled();
  assert.equal(ui.requests.length, 2);
  assert.equal(ui.requests[0].options.method, "POST");
  assert.equal(ui.requests[1].options.method, undefined);
  assert.equal(ui.requests[1].options.body, undefined);
  assert.equal(ui.requests[1].url, "https://lumen.test/echos/?page=1#echo-7");
  assert.equal(ui.requests[0].options.headers["X-Lumen-Navigation"], "true");
});
