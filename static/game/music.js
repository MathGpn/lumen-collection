(() => {
  "use strict";
  const controls = document.getElementById("audio-controls");
  const toggle = document.getElementById("music-toggle");
  const slider = document.getElementById("music-volume");
  if (!controls || !toggle || !slider || typeof window.Howl !== "function") return;
  const key = "lumen.music.v1";
  let enabled = true;
  let volume = 0.15;
  let position = 0;
  let unlocked = false;
  let unavailable = false;
  let music = null;
  let duckTimer = null;
  try {
    const saved = JSON.parse(localStorage.getItem(key));
    if (typeof saved?.enabled === "boolean") enabled = saved.enabled;
    if (Number.isFinite(saved?.volume)) volume = Math.max(0, Math.min(1, saved.volume));
    unlocked = sessionStorage.getItem(key + ".unlocked") === "true";
    const progress = Number(sessionStorage.getItem(key + ".position"));
    if (Number.isFinite(progress) && progress >= 0) position = progress;
  } catch { /* Storage is optional. */ }
  const render = () => {
    toggle.textContent = unavailable ? "Musique indisponible" : enabled ? "Musique activée" : "Musique coupée";
    toggle.setAttribute("aria-pressed", String(enabled && !unavailable));
    toggle.setAttribute("aria-label", enabled ? "Couper la musique d'ambiance" : "Activer la musique d'ambiance");
    toggle.disabled = unavailable;
    slider.disabled = unavailable;
    slider.value = String(Math.round(volume * 100));
    slider.setAttribute("aria-valuetext", Math.round(volume * 100) + " %");
  };
  const save = () => {
    try { localStorage.setItem(key, JSON.stringify({ enabled, volume })); } catch {}
  };
  const remember = () => {
    try {
      const current = music?.seek();
      if (typeof current === "number" && Number.isFinite(current)) position = current;
      sessionStorage.setItem(key + ".position", String(position));
    } catch {}
  };
  const pause = () => { remember(); try { music?.pause(); } catch {} };
  const fail = () => { unavailable = true; pause(); render(); };
  const start = () => {
    if (!unlocked || !enabled || unavailable || volume === 0 || document.hidden) return;
    try {
      if (!music) {
        music = new window.Howl({
          src: [controls.dataset.musicSrc], format: ["wav"], loop: true,
          volume, autoplay: false,
          onload: () => { try { const duration = music.duration(); music.seek(duration > 0 ? position % duration : 0); start(); } catch { fail(); } },
          onloaderror: fail,
          // Another user gesture may unlock playback after an autoplay rejection.
          onplayerror: () => { try { music.pause(); } catch {} unlocked = false; },
        });
      }
      if (music.state() === "loaded" && !music.playing()) music.play();
    } catch { fail(); }
  };
  const unlock = () => { unlocked = true; try { sessionStorage.setItem(key + ".unlocked", "true"); } catch {} start(); };
  document.addEventListener("pointerdown", unlock);
  document.addEventListener("keydown", unlock);
  toggle.addEventListener("click", () => {
    enabled = !enabled; unlocked = true; save(); render();
    if (enabled) start(); else pause();
  });
  slider.addEventListener("input", () => {
    volume = Math.max(0, Math.min(1, Number(slider.value) / 100));
    try { music?.volume(volume); } catch { fail(); }
    save(); render(); if (volume === 0) pause(); else start();
  });
  document.addEventListener("visibilitychange", () => { if (document.hidden) pause(); else start(); });
  window.addEventListener("pagehide", pause);
  window.addEventListener("pageshow", start);
  window.addEventListener("storage", (event) => {
    if (event.key !== key) return;
    try {
      const saved = JSON.parse(event.newValue);
      if (!saved || saved.enabled === false) { enabled = false; pause(); render(); }
    } catch {}
  });
  document.addEventListener("lumen:audio", () => {
    if (!music || !enabled || unavailable) return;
    try { music.volume(volume * 0.3); } catch { return; }
    clearTimeout(duckTimer);
    duckTimer = setTimeout(() => { try { music?.volume(volume); } catch {} }, 1800);
  });
  render();
  start();
})();
