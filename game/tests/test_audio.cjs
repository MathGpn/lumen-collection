const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");
const source = readFileSync(join(__dirname, "../../static/game/audio.js"), "utf8");

function page({ saved = null, blocked = false, loaded = true, throws = false, supported = true } = {}) {
  const events = new Map();
  const elements = new Map();
  for (const id of ["audio-controls", "sound-toggle", "sound-volume"]) {
    elements.set(id, {
      hidden: true, dataset: { audioSrc: "/static/game/audio/effects.wav" }, attrs: {},
      setAttribute(key, value) { this.attrs[key] = value; },
      addEventListener(event, handler) { events.set(`${id}:${event}`, handler); },
    });
  }
  const storage = new Map(saved === null ? [] : [["lumen.audio.v1", saved]]);
  const sounds = [];
  const document = {
    hidden: false, getElementById: (id) => elements.get(id),
    addEventListener: (event, handler) => events.set(`document:${event}`, handler),
  };
  const window = {
    addEventListener: (event, handler) => events.set(`window:${event}`, handler),
  };
  if (supported) window.Howl = class {
    constructor(options) {
      if (throws) throw new Error("Unsupported audio");
      this.options = options; this.plays = []; this.stops = 0; this.level = options.volume;
      sounds.push(this);
    }
    state() { return loaded ? "loaded" : "loading"; }
    play(name) { this.plays.push(name); }
    stop() { this.stops++; }
    volume(value) { this.level = value; }
  };
  runInNewContext(source, { document, window, localStorage: {
    getItem(key) { if (blocked) throw new Error("Blocked"); return storage.get(key) ?? null; },
    setItem(key, value) { if (blocked) throw new Error("Blocked"); storage.set(key, value); },
  } });
  return { window, document, sounds, storage, elements,
    click: () => events.get("sound-toggle:click")(),
    input(value) { elements.get("sound-volume").value = value; events.get("sound-volume:input")(); },
    hide() { document.hidden = true; events.get("document:visibilitychange")(); },
    load() { loaded = true; sounds[0].options.onload(); },
    storageEvent(value) { events.get("window:storage")({ key: "lumen.audio.v1", newValue: value }); },
  };
}

test("default is enabled and loads only on the first effect", () => {
  const ui = page();
  assert.equal(ui.sounds.length, 0);
  assert.equal(ui.elements.get("sound-toggle").attrs["aria-pressed"], "true");
  ui.window.LumenAudio.play("opening");
  assert.deepEqual(ui.sounds[0].plays, ["opening"]);
  ui.click();
  assert.equal(JSON.parse(ui.storage.get("lumen.audio.v1")).enabled, false);
});

test("volume and mute persist; muted, zero-volume and hidden pages never play", () => {
  const ui = page({ saved: JSON.stringify({ enabled: true, volume: 0.25 }) });
  assert.equal(ui.sounds.length, 0);
  ui.window.LumenAudio.play("opening");
  assert.equal(ui.sounds[0].level, 0.25);
  ui.input("60");
  assert.equal(ui.sounds[0].level, 0.6);
  assert.equal(JSON.parse(ui.storage.get("lumen.audio.v1")).volume, 0.6);
  ui.input("0");
  ui.window.LumenAudio.play("reveal-rare");
  ui.input("60");
  ui.hide();
  ui.window.LumenAudio.play("reveal-legendary");
  ui.document.hidden = false;
  ui.click();
  ui.window.LumenAudio.play("error");
  assert.deepEqual(ui.sounds[0].plays, ["opening"]);
});

test("mute while loading cancels the queued preview", () => {
  const ui = page({ loaded: false });
  ui.window.LumenAudio.play("opening");
  ui.click();
  ui.load();
  assert.deepEqual(ui.sounds[0].plays, []);
});

test("only the latest effect is played when loading completes", () => {
  const ui = page({ loaded: false });
  ui.window.LumenAudio.play("opening");
  ui.window.LumenAudio.play("reveal-rare");
  ui.load();
  assert.deepEqual(ui.sounds[0].plays, ["reveal-rare"]);
});

test("blocked or malformed storage leaves audio controllable", () => {
  for (const options of [{ blocked: true }, { saved: "invalid JSON" }]) {
    const ui = page(options);
    ui.window.LumenAudio.play("reveal-common");
    assert.deepEqual(ui.sounds[0].plays, ["reveal-common"]);
  }
});

test("a load or constructor error disables audio without throwing", () => {
  const failedLoad = page();
  failedLoad.window.LumenAudio.play("opening");
  failedLoad.sounds[0].options.onloaderror();
  failedLoad.window.LumenAudio.play("opening");
  assert.equal(failedLoad.elements.get("sound-toggle").textContent, "Son indisponible");
  assert.equal(failedLoad.elements.get("sound-toggle").disabled, true);
  const failedConstructor = page({ throws: true });
  assert.doesNotThrow(() => failedConstructor.window.LumenAudio.play("opening"));
  assert.equal(failedConstructor.elements.get("sound-toggle").disabled, true);
});

test("muting from another tab immediately stops this tab", () => {
  const ui = page();
  ui.window.LumenAudio.play("reveal-common");
  ui.storageEvent(JSON.stringify({ enabled: false, volume: 0.4 }));
  ui.window.LumenAudio.play("opening");
  assert.deepEqual(ui.sounds[0].plays, ["reveal-common"]);
  assert.equal(ui.elements.get("sound-toggle").attrs["aria-pressed"], "false");
});

test("missing Howler leaves the controls hidden and the game independent", () => {
  const ui = page({ supported: false });
  assert.equal(ui.elements.get("audio-controls").hidden, true);
  assert.equal(ui.window.LumenAudio, undefined);
});
