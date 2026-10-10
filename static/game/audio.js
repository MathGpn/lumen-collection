(() => {
  "use strict";
  const controls = document.getElementById("audio-controls");
  const toggle = document.getElementById("sound-toggle");
  const slider = document.getElementById("sound-volume");
  if (!controls || !toggle || !slider || typeof window.Howl !== "function") return;

  const storageKey = "lumen.audio.v1";
  const sprites = {
    opening: [0, 500],
    "reveal-common": [700, 550],
    "reveal-uncommon": [1400, 650],
    "reveal-rare": [2200, 850],
    "reveal-epic": [5400, 1050],
    "reveal-legendary": [3300, 1250],
    "reveal-superlegend": [6650, 1500],
    error: [4800, 350],
  };
  let enabled = true;
  let volume = 0.4;
  let sound = null;
  let unavailable = false;
  let pending = null;
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey));
    if (typeof saved?.enabled === "boolean") enabled = saved.enabled;
    if (typeof saved?.volume === "number" && Number.isFinite(saved.volume)) {
      volume = Math.min(1, Math.max(0, saved.volume));
    }
  } catch { /* Audio remains usable when browser storage is blocked. */ }

  const render = () => {
    toggle.textContent = unavailable ? "Son indisponible" : enabled ? "Son activé" : "Son coupé";
    toggle.setAttribute("aria-pressed", String(enabled && !unavailable));
    toggle.setAttribute("aria-label", unavailable ? "Effets sonores indisponibles"
      : enabled ? "Couper les effets sonores" : "Activer les effets sonores");
    toggle.disabled = unavailable;
    slider.disabled = unavailable;
    slider.value = String(Math.round(volume * 100));
    slider.setAttribute("aria-valuetext", `${Math.round(volume * 100)} %`);
  };
  const save = () => {
    try { localStorage.setItem(storageKey, JSON.stringify({ enabled, volume })); }
    catch { /* Keep the preference for this page when storage is unavailable. */ }
  };
  const stop = () => {
    pending = null;
    try { sound?.stop(); } catch { /* Sound must never interrupt the game. */ }
  };
  const fail = () => {
    unavailable = true;
    stop();
    render();
  };
  const play = (name) => {
    if (!enabled || unavailable || volume === 0 || document.hidden
        || !Object.hasOwn(sprites, name)) return;
    pending = { name, time: Date.now() };
    try {
      if (!sound) {
        sound = new window.Howl({
          src: [controls.dataset.audioSrc],
          format: ["wav"],
          sprite: sprites,
          volume,
          autoplay: false,
          onload: () => {
            const queued = pending;
            if (queued && Date.now() - queued.time < 1000) play(queued.name);
            else pending = null;
          },
          onloaderror: fail,
          // Do not replay a stale result later when the browser unlocks audio.
          onplayerror: (id) => { try { sound?.stop(id); } catch {} },
        });
      }
      // Queue only the latest recent effect, never an entire draw during a slow load.
      if (sound.state() !== "loaded") return;
      pending = null;
      sound.stop();
      sound.play(name);
      if (typeof window.CustomEvent === "function") document.dispatchEvent(new window.CustomEvent("lumen:audio"));
    } catch { fail(); }
  };

  window.LumenAudio = Object.freeze({ play, stop });
  toggle.addEventListener("click", () => {
    enabled = !enabled;
    save();
    render();
    if (enabled) play("reveal-common");
    else stop();
  });
  slider.addEventListener("input", () => {
    volume = Math.min(1, Math.max(0, Number(slider.value) / 100));
    try { sound?.volume(volume); } catch { fail(); }
    if (volume === 0) stop();
    save();
    render();
  });
  document.addEventListener("visibilitychange", () => { if (document.hidden) stop(); });
  window.addEventListener("pagehide", stop);
  window.addEventListener("storage", (event) => {
    if (event.key !== storageKey) return;
    // The next page reads the complete preference; a mute in another tab is immediate.
    try {
      const saved = JSON.parse(event.newValue);
      if (saved?.enabled === false || event.newValue === null) {
        enabled = false;
        stop();
        render();
      }
    } catch { /* Ignore malformed preferences. */ }
  });
  render();
  controls.hidden = false;
})();
