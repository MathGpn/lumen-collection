(() => {
  const init = () => {
    "use strict";
    window.LumenWeeklyBusy = false;
    window.LumenWeeklyOpening = false;
    const form = document.getElementById("weekly-form");
    const next = document.getElementById("weekly-next");
    if (!form || !next || !window.fetch || !window.LumenReveal) return;
    const drawForm = document.getElementById("draw-form");
    const panel = document.getElementById("weekly-results");
    const grid = panel.querySelector(".weekly-result-grid");
    const progress = document.getElementById("weekly-progress");
    const error = document.getElementById("draw-error");
    const button = form.querySelector("button");
    const key = "lumen.weekly." + drawForm.dataset.user;
    let results = [], index = 0, week = null, busy = false;
    const saved = (suffix) => { try { return sessionStorage.getItem(key + suffix); } catch { return null; } };
    const store = (suffix, value) => { try { sessionStorage.setItem(key + suffix, value); } catch {} };
    const render = () => {
      const active = results.length > 0 && index < results.length;
      window.LumenWeeklyBusy = busy || active;
      window.LumenWeeklyOpening = busy;
      drawForm.hidden = active;
      next.hidden = !active;
      next.disabled = busy;
      next.textContent = "Ouvrir la capsule " + (index + 1) + " / " + results.length;
      progress.hidden = !results.length;
      progress.textContent = index + " / " + results.length + " capsules ouvertes";
      button.disabled = busy || active || drawForm.dataset.emailVerified !== "true";
      if (results.length && !active) button.textContent = "Revoir mes cinq Lumens";
      window.LumenUpdateGame?.();
      // The main game updater also knows about weekly activity.
      button.disabled = busy || active || drawForm.dataset.emailVerified !== "true";
    };
    const card = (item) => {
      const node = document.createElement("article"); node.className = "weekly-result " + item.rarity;
      const image = document.createElement("img"); image.src = item.image; image.alt = item.name; image.width = 140; image.height = 140;
      const title = document.createElement("h3"); title.textContent = item.name;
      const rarity = document.createElement("span"); rarity.className = "rarity " + item.rarity; rarity.textContent = item.rarity_label;
      const badge = document.createElement("p"); badge.textContent = item.new ? "Nouvelle découverte" : "Un compagnon de plus";
      node.append(image, title, rarity, badge); return node;
    };
    const prepare = (data, replay = false) => {
      results = data.results; week = data.week;
      const count = Number(saved(".progress." + week));
      index = replay ? 0 : Number.isInteger(count) && count >= 0 && count <= results.length ? count : 0;
      grid.replaceChildren(...results.slice(0, index).map(card));
      panel.hidden = index === 0;
      if (index < results.length) {
        document.getElementById("draw-result").hidden = true;
        document.getElementById("capsule").hidden = false;
        document.getElementById("draw-heading").textContent = "Tes capsules de la semaine.";
        document.getElementById("draw-description").textContent = "Clique pour découvrir le prochain Lumen.";
      }
      document.getElementById("weekly-results-title").textContent = "Tes Lumens de la semaine";
      render();
    };
    const initial = document.getElementById("weekly-data");
    if (initial) prepare(JSON.parse(initial.textContent));
    const token = saved("");
    if (/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(token || "")) form.elements.request_id.value = token;
    next.addEventListener("click", async () => {
      if (busy || index >= results.length || window.LumenReveal.busy) return;
      busy = true; error.hidden = true; render();
      try {
        window.LumenAudio?.play("opening");
        await window.LumenReveal.run([results[index]]);
        grid.append(card(results[index])); index++;
        store(".progress." + week, String(index));
        panel.hidden = false;
      } catch {
        error.textContent = "La révélation a été interrompue. Réessaie cette capsule."; error.hidden = false;
      } finally {
        busy = false; render();
        if (index < results.length) next.focus({preventScroll: true});
        else document.getElementById("weekly-results-title").focus({preventScroll: true});
      }
    });
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (busy || window.LumenReveal.busy || window.LumenWeeklyBusy) return;
      busy = true; window.LumenWeeklyBusy = true; window.LumenWeeklyOpening = true; button.disabled = true;
      window.LumenUpdateGame?.(); error.hidden = true;
      store("", form.elements.request_id.value);
      const abort = new AbortController(); const timeout = setTimeout(() => abort.abort(), 20000);
      try {
        const response = await fetch(form.action, {method: "POST", body: new URLSearchParams(new FormData(form)), headers: {Accept: "application/json"}, credentials: "same-origin", signal: abort.signal});
        if (response.redirected) { window.location.assign(response.url); return; }
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || "Réessaie dans un instant.");
        if (!Array.isArray(data.results) || data.results.length !== 5) throw new Error("Réponse inattendue.");
        window.LumenUpdateGame?.(data);
        form.elements.request_id.value = data.next_request_id;
        try { sessionStorage.removeItem(key); } catch {}
        const completed = Number(saved(".progress." + data.week)) === 5;
        prepare(data, completed);
        store(".progress." + data.week, String(index));
        document.getElementById("draw-stage").scrollIntoView({block: "center", behavior: "auto"});
      } catch (err) {
        error.textContent = "Réessaie : tes cinq résultats sont conservés. " + (err.name === "AbortError" ? "Connexion trop lente." : err.message); error.hidden = false;
      } finally {
        clearTimeout(timeout); busy = false; render();
        if (!next.hidden) next.focus({preventScroll: true});
      }
    });
  };
  document.addEventListener?.("lumen:page", init);
  init();
})();
