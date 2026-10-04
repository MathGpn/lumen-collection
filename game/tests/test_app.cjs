const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");

const source = readFileSync(join(__dirname, "../../static/game/app.js"), "utf8");
const requestId = "00000000-0000-4000-8000-000000000001";

// Exercise real submit handlers, including reloads and lost server responses.
function page({ balance = 1, verified = true, pending = null, fetch, hadResult = true, audio }) {
  const elements = new Map();
  const element = (id) => {
    if (!elements.has(id)) elements.set(id, {
      hidden: false, textContent: "", classList: { add() {}, remove() {} },
      setAttribute() {}, removeAttribute() {},
    });
    return elements.get(id);
  };
  const form = element("draw-form");
  form.dataset = { user: "1", emailVerified: String(verified) };
  form.elements = { request_id: { value: requestId } };
  form.action = "/tirage/";
  let submit;
  form.addEventListener = (_, handler) => { submit = handler; };
  element("draw-result").hidden = !hadResult;
  element("[data-balance]").textContent = String(balance);
  const storage = new Map(pending ? [["lumen.pending.1", pending]] : []);
  runInNewContext(source, {
    document: {
      getElementById: element, querySelector: element,
      querySelectorAll: (selector) => [element(selector)],
    },
    window: { fetch, crypto: { randomUUID() {} }, matchMedia: () => ({ matches: true }), LumenAudio: audio },
    fetch, AbortController, URLSearchParams,
    FormData: class { constructor() { return [["request_id", form.elements.request_id.value]]; } },
    sessionStorage: {
      getItem: (key) => storage.get(key),
      setItem: (key, value) => storage.set(key, value),
      removeItem: (key) => storage.delete(key),
    },
    setTimeout, clearTimeout,
  });
  return { element, form, storage, submit: () => submit({ preventDefault() {} }) };
}

function response(data, status = 200) {
  return {
    ok: status === 200, status, redirected: false,
    headers: { get: () => "application/json" }, json: async () => data,
  };
}

test("lost response preserves the previous result and request ID for retry", async () => {
  const ui = page({ fetch: async () => { throw new Error("offline"); } });
  await ui.submit();
  assert.equal(ui.element("draw-result").hidden, false);
  assert.equal(ui.element("capsule").hidden, true);
  assert.equal(ui.element("draw-error").hidden, false);
  assert.equal(ui.element("draw-button").disabled, false);
  assert.equal(ui.element("draw-button-label").textContent, "Réessayer le même tirage");
  assert.equal(ui.storage.get("lumen.pending.1"), requestId);
});

test("reload can recover a pending draw even after the last credit was spent", async () => {
  let submittedId;
  const ui = page({ balance: 0, pending: requestId, fetch: async (_, options) => {
    submittedId = options.body.get("request_id");
    return response({
      balance: 0, email_verified: true, daily_available: false,
      draw_message: "Prochain bonus à minuit, heure de Paris.",
      name: "Mousse", image: "/mousse.svg", rarity: "common", rarity_label: "Commun",
      new: true, description: "Un esprit.", discovered: 1, total_draws: 1,
      next_request_id: "00000000-0000-4000-8000-000000000002",
    });
  } });
  assert.equal(ui.element("draw-button").disabled, false);
  await ui.submit();
  assert.equal(submittedId, requestId);
  assert.equal(ui.element("draw-result").hidden, false);
  assert.equal(ui.element("result-name").textContent, "Mousse");
  assert.equal(ui.element("draw-button").disabled, true);
  assert.equal(ui.element(".draw-footnote").textContent, "Prochain bonus à minuit, heure de Paris.");
  assert.equal(ui.element(".daily-card button").disabled, true);
  assert.equal(ui.storage.size, 0);
});

test("empty wallet without a pending draw stays disabled", () => {
  const ui = page({ balance: 0, fetch: async () => assert.fail("Unexpected draw") });
  assert.equal(ui.element("draw-button").disabled, true);
});

test("pending recovery cannot enable an unverified account", () => {
  const ui = page({ verified: false, pending: requestId, fetch: async () => {} });
  assert.equal(ui.element("draw-button").disabled, true);
});

test("a stale page uses the server balance after rejection and stops retries", async () => {
  const ui = page({ fetch: async () => response({
    error: "Plus de crédits.", balance: 0, email_verified: true,
    daily_available: false, draw_message: "Prochain bonus à minuit, heure de Paris.",
  }, 409) });
  await ui.submit();
  assert.equal(ui.element("[data-balance]").textContent, 0);
  assert.equal(ui.element("draw-button").disabled, true);
  assert.equal(ui.element("draw-result").hidden, false);
  assert.equal(ui.storage.size, 0);
});

test("invalid saved IDs cannot enable a draw from an empty wallet", () => {
  const ui = page({ balance: 0, pending: "------------------------------------", fetch: async () => {} });
  assert.equal(ui.element("draw-button").disabled, true);
});

test("sound follows a confirmed reveal and reports failures without a reveal", async () => {
  const calls = [];
  const audio = { play: (name) => calls.push(name) };
  const ui = page({ audio, fetch: async () => response({
    balance: 0, email_verified: true, daily_available: false, draw_message: "Demain.",
    name: "Hélios", image: "/helios.svg", rarity: "legendary", rarity_label: "Légendaire",
    new: true, description: "Un esprit.", discovered: 1, total_draws: 1,
    next_request_id: "00000000-0000-4000-8000-000000000002",
  }) });
  await ui.submit();
  assert.deepEqual(calls, ["opening", "reveal-legendary"]);
  calls.length = 0;
  const offline = page({ audio, fetch: async () => { throw new Error("offline"); } });
  await offline.submit();
  assert.deepEqual(calls, ["opening", "error"]);
});

test("an audio failure cannot turn a successful draw into a retry", async () => {
  const ui = page({ audio: { play() { throw new Error("Audio unavailable"); } }, fetch: async () => response({
    balance: 0, email_verified: true, daily_available: false, draw_message: "Demain.",
    name: "Mousse", image: "/mousse.svg", rarity: "common", rarity_label: "Commun",
    new: true, description: "Un esprit.", discovered: 1, total_draws: 1,
    next_request_id: "00000000-0000-4000-8000-000000000002",
  }) });
  await ui.submit();
  assert.equal(ui.element("result-name").textContent, "Mousse");
  assert.equal(ui.element("draw-error").hidden, true);
  assert.equal(ui.storage.size, 0);
});
