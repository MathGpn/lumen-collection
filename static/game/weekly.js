(() => {
  "use strict";
  const form = document.getElementById("weekly-form");
  if (!form || !window.fetch || !window.LumenReveal) return;
  let busy = false;
  const button = form.querySelector("button");
  const classic = document.getElementById("draw-button");
  const error = document.getElementById("draw-error");
  const key = "lumen.weekly." + document.getElementById("draw-form").dataset.user;
  try { const saved = sessionStorage.getItem(key); if (/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(saved || "")) form.elements.request_id.value = saved; } catch {}
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy || window.LumenReveal.busy || document.getElementById("draw-stage").classList.contains("drawing")) return;
    busy = true; window.LumenWeeklyBusy = true; button.disabled = true; classic.disabled = true; error.hidden = true;
    const started = Date.now();
    try { sessionStorage.setItem(key, form.elements.request_id.value); } catch {}
    const abort = new AbortController(); const timeout = setTimeout(() => abort.abort(), 20000);
    try {
      const response = await fetch(form.action, {method: "POST", body: new URLSearchParams(new FormData(form)), headers: {Accept: "application/json"}, credentials: "same-origin", signal: abort.signal});
      if (response.redirected) { window.location.assign(response.url); return; }
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Réessaie dans un instant.");
      window.LumenUpdateGame?.(data);
      form.elements.request_id.value = data.next_request_id;
      try { sessionStorage.removeItem(key); } catch {}
      const panel = document.getElementById("weekly-results");
      panel.hidden = true;
      const grid = panel.querySelector(".weekly-result-grid"); grid.replaceChildren();
      data.results.forEach((item) => {
        const card = document.createElement("article"); card.className = "weekly-result " + item.rarity;
        const image = document.createElement("img"); image.src = item.image; image.alt = item.name; image.width = 140; image.height = 140;
        const title = document.createElement("h3"); title.textContent = item.name;
        const rarity = document.createElement("span"); rarity.className = "rarity " + item.rarity; rarity.textContent = item.rarity_label;
        const badge = document.createElement("p"); badge.textContent = item.new ? "Nouvelle découverte" : "Un compagnon de plus";
        card.append(image, title, rarity, badge); grid.append(card);
      });
      try { window.LumenAudio?.play("opening"); } catch {}
      document.getElementById("draw-stage").scrollIntoView({block: "center", behavior: "auto"});
      await window.LumenReveal.run(data.results, started);
      panel.hidden = false;
      button.textContent = data.week === data.current_week ? "Revoir mes cinq Lumens" : "Ouvrir gratuitement · 5 Lumens";
      document.getElementById("weekly-results-title").textContent = data.week === data.current_week ? "Tes cinq Lumens de la semaine" : "Tes cinq Lumens · semaine du " + data.week;
      panel.scrollIntoView({block: "start", behavior: "auto"});
      document.getElementById("weekly-results-title").focus({preventScroll: true});
    } catch (err) {
      error.textContent = "Ouverture interrompue. Réessaie : tes cinq résultats sont conservés. " + (err.name === "AbortError" ? "Connexion trop lente." : err.message);
      error.hidden = false;
    } finally {
      clearTimeout(timeout); busy = false; window.LumenWeeklyBusy = false; button.disabled = false;
      window.LumenUpdateGame?.();
    }
  });
})();
