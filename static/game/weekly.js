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
    const key = "lumen.weekly." + drawForm.dataset.user + "." + form.dataset.week;
    let results = [], index = 0, revealUrl = null, busy = false, awaitingConfirmation = false;
    let completed = form.dataset.completed === "true";
    const render = () => {
      const active = results.length > 0 && index < results.length;
      window.LumenWeeklyBusy = busy || active;
      window.LumenWeeklyOpening = busy;
      form.dataset.completed = String(completed);
      drawForm.hidden = active;
      next.hidden = !active;
      next.disabled = busy;
      next.textContent = awaitingConfirmation ? "Confirmer cette révélation" : "Ouvrir la capsule " + (index + 1) + " / " + results.length;
      progress.hidden = !results.length;
      progress.textContent = index + " / " + results.length + " capsules ouvertes";
      if (completed) button.textContent = "Capsule déjà ouverte cette semaine ✓";
      window.LumenUpdateGame?.();
      button.disabled = completed || busy || active || drawForm.dataset.emailVerified !== "true";
    };
    const card = (item) => {
      const node = document.createElement("article"); node.className = "weekly-result " + item.rarity;
      const image = document.createElement("img"); image.src = item.image; image.alt = item.name; image.width = 140; image.height = 140;
      const title = document.createElement("h3"); title.textContent = item.name;
      const rarity = document.createElement("span"); rarity.className = "rarity " + item.rarity; rarity.textContent = item.rarity_label;
      const badge = document.createElement("p"); badge.textContent = item.new ? "Nouvelle découverte" : "Un compagnon de plus";
      node.append(image, title, rarity, badge); return node;
    };
    const prepare = (data) => {
      results = data.results;
      revealUrl = data.reveal_url;
      index = data.revealed_count;
      completed = index === 5;
      grid.replaceChildren(...results.slice(0, index).map(card));
      panel.hidden = completed || index === 0;
      if (!completed && index < results.length) {
        document.getElementById("draw-result").hidden = true;
        document.getElementById("capsule").hidden = false;
        document.getElementById("draw-heading").textContent = "Tes capsules de la semaine.";
        document.getElementById("draw-description").textContent = "Clique pour découvrir le prochain Lumen.";
      }
      render();
    };
    const initial = document.getElementById("weekly-data");
    if (initial) prepare(JSON.parse(initial.textContent));
    let token;
    try { token = sessionStorage.getItem(key); } catch {}
    if (/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(token || "")) form.elements.request_id.value = token;
    next.addEventListener("click", async () => {
      if (busy || completed || index >= results.length || window.LumenReveal.busy) return;
      busy = true; error.hidden = true; render();
      const abort = new AbortController();
      let timeout;
      try {
        if (!awaitingConfirmation) {
          window.LumenAudio?.play("opening");
          await window.LumenReveal.run([results[index]]);
          awaitingConfirmation = true;
        }
        timeout = setTimeout(() => abort.abort(), 20000);
        const body = new URLSearchParams({position: String(index + 1), csrfmiddlewaretoken: form.elements.csrfmiddlewaretoken.value});
        const response = await fetch(revealUrl, {method: "POST", body, headers: {Accept: "application/json"}, credentials: "same-origin", signal: abort.signal});
        if (response.redirected) { window.location.assign(response.url); return; }
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || "Réessaie dans un instant.");
        if (!Number.isInteger(data.revealed_count) || data.revealed_count <= index || data.revealed_count > 5) throw new Error("Réponse inattendue.");
        index = data.revealed_count;
        completed = index === 5;
        awaitingConfirmation = false;
        grid.replaceChildren(...results.slice(0, index).map(card));
        panel.hidden = false;
      } catch {
        error.textContent = awaitingConfirmation ? "La confirmation a échoué. Réessaie pour enregistrer ta progression." : "La révélation a été interrompue. Réessaie cette capsule.";
        error.hidden = false;
      } finally {
        clearTimeout(timeout); busy = false; render();
        if (index < results.length) next.focus({preventScroll: true});
        else document.getElementById("weekly-results-title").focus({preventScroll: true});
      }
    });
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (completed || busy || window.LumenReveal.busy || window.LumenWeeklyBusy || button.disabled) return;
      busy = true; window.LumenWeeklyBusy = true; window.LumenWeeklyOpening = true; button.disabled = true;
      window.LumenUpdateGame?.(); error.hidden = true;
      try { sessionStorage.setItem(key, form.elements.request_id.value); } catch {}
      const abort = new AbortController(); const timeout = setTimeout(() => abort.abort(), 20000);
      try {
        const response = await fetch(form.action, {method: "POST", body: new URLSearchParams(new FormData(form)), headers: {Accept: "application/json"}, credentials: "same-origin", signal: abort.signal});
        if (response.redirected) { window.location.assign(response.url); return; }
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || "Réessaie dans un instant.");
        if (!Array.isArray(data.results) || !Number.isInteger(data.revealed_count) || data.revealed_count < 0 || data.revealed_count > 5 || data.results.length !== (data.revealed_count === 5 ? 0 : 5)) throw new Error("Réponse inattendue.");
        window.LumenUpdateGame?.(data);
        form.elements.request_id.value = data.next_request_id;
        try { sessionStorage.removeItem(key); } catch {}
        prepare(data);
        if (!completed) document.getElementById("draw-stage").scrollIntoView({block: "center", behavior: "auto"});
      } catch (err) {
        error.textContent = "Réessaie : tes cinq résultats sont conservés. " + (err.name === "AbortError" ? "Connexion trop lente." : err.message); error.hidden = false;
      } finally {
        clearTimeout(timeout); busy = false; render();
        if (!next.hidden) next.focus({preventScroll: true});
      }
    });
    render();
  };
  document.addEventListener?.("lumen:page", init);
  init();
})();
