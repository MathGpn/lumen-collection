(() => {
  const init = () => {
    "use strict";
    window.LumenReveal = null;
    const stage = document.getElementById("draw-stage");
    if (!stage) return;
    const capsule = document.getElementById("capsule");
    const result = document.getElementById("draw-result");
    const status = document.getElementById("capsule-status");
    const skip = document.getElementById("opening-skip");
    const progress = document.getElementById("opening-progress");
    let skipped = false;
    let wake;
    const sound = (name) => { try { window.LumenAudio?.play(name); } catch {} };
    const wait = (ms) => skipped ? Promise.resolve() : new Promise((resolve) => {
      const timer = setTimeout(() => { wake = null; resolve(); }, Math.max(0, ms));
      wake = () => { clearTimeout(timer); wake = null; resolve(); };
    });
    skip?.addEventListener("click", () => { skipped = true; wake?.(); });
    const show = (data) => {
      const rarity = ["common", "uncommon", "rare", "epic", "legendary", "superlegend"].includes(data.rarity) ? data.rarity : "common";
      stage.dataset.rarity = rarity;
      result.className = "draw-result " + rarity;
      const img = document.getElementById("result-image");
      img.src = data.image; img.alt = data.name;
      document.getElementById("result-name").textContent = data.name;
      document.getElementById("result-rarity").textContent = data.rarity_label;
      document.getElementById("result-rarity").className = "rarity " + rarity;
      document.getElementById("result-badge").textContent = data.new ? "Nouvelle découverte" : "Un compagnon de plus";
      document.getElementById("draw-heading").textContent = data.new ? "Un nouvel ami dans l'archipel." : "Les retrouvailles font aussi plaisir.";
      document.getElementById("draw-description").textContent = data.description;
      result.hidden = false; capsule.hidden = true;
      stage.classList.remove("drawing", "opening"); stage.classList.add("revealed");
      result.classList.add("is-revealed"); status.hidden = true;
    };
    window.LumenReveal = {
      busy: false,
      async run(results, started = Date.now()) {
        if (this.busy) return;
        this.busy = true; skipped = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        skip.hidden = skipped; progress.hidden = results.length === 1;
        stage.setAttribute("aria-busy", "true");
        try {
          for (let i = 0; i < results.length; i++) {
            if (skipped) break;
            const data = results[i];
            progress.textContent = "Lumen " + (i + 1) + " / " + results.length;
            result.hidden = true; result.classList.remove("is-revealed"); capsule.hidden = false;
            stage.classList.remove("opening", "revealed"); stage.removeAttribute("data-rarity");
            stage.classList.add("drawing"); status.hidden = false; status.textContent = "Une lumière s'éveille…";
            if (i > 0) sound("opening");
            await wait(i === 0 ? 2100 - (Date.now() - started) : 2100);
            if (skipped) break;
            stage.dataset.rarity = data.rarity;
            stage.classList.add("opening"); status.textContent = "L'esprit approche…";
            await wait(900);
            if (skipped) break;
            show(data); sound("reveal-" + data.rarity);
            await wait(1000);
          }
          if (skipped) { show(results[results.length - 1]); sound("reveal-" + results[results.length - 1].rarity); }
        } finally {
          this.busy = false; skip.hidden = true; progress.hidden = true;
          stage.classList.remove("drawing", "opening"); stage.removeAttribute("aria-busy"); status.hidden = true;
        }
      },
    };
  };
  document.addEventListener?.("lumen:page", init);
  init();
})();
