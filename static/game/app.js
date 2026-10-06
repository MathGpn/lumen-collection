(() => {
  "use strict";
  const form = document.getElementById("draw-form");
  if (!form || !window.fetch || !window.crypto?.randomUUID) return;
  const stage = document.getElementById("draw-stage");
  const capsule = document.getElementById("capsule");
  const result = document.getElementById("draw-result");
  const button = document.getElementById("draw-button");
  const label = document.getElementById("draw-button-label");
  const error = document.getElementById("draw-error");
  const status = document.getElementById("capsule-status");
  const idInput = form.elements.request_id;
  const storageKey = `lumen.pending.${form.dataset.user}`;
  let verified = form.dataset.emailVerified === "true";
  let balance = Number(document.querySelector("[data-balance]").textContent);
  let pendingRetry = false;
  let busy = false;
  const playSound = (name) => {
    try { window.LumenAudio?.play(name); } catch { /* Audio is optional. */ }
  };
  const updateButton = () => {
    button.disabled = !verified || (balance === 0 && !pendingRetry);
    label.textContent = pendingRetry ? "Réessayer le même tirage" : "Ouvrir une capsule";
  };
  const updateState = (data) => {
    if (typeof data.balance !== "number") return;
    balance = data.balance;
    if (typeof data.market_balance === "number") document.querySelectorAll("[data-market-balance]").forEach((el) => { el.textContent = data.market_balance; });
    verified = data.email_verified;
    document.querySelectorAll("[data-balance]").forEach((el) => { el.textContent = balance; });
    document.querySelector(".draw-footnote").textContent = data.draw_message;
    const dailyButton = document.querySelector(".daily-card button");
    dailyButton.disabled = !verified || !data.daily_available;
    dailyButton.textContent = !verified ? "Vérifie ton email pour recevoir le bonus"
      : data.daily_available ? "Réclamer mes 5 capsules ↗" : "Bonus reçu aujourd'hui ✓";
    const challenge = data.challenge;
    const challengeButton = document.getElementById("challenge-button");
    if (challenge && challengeButton) {
      document.getElementById("challenge-count").textContent = challenge.current;
      document.getElementById("challenge-progress").value = challenge.current;
      document.getElementById("challenge-progress").max = challenge.target;
      const title = document.getElementById("challenge-title");
      if (title) {
        title.textContent = challenge.title;
        document.getElementById("challenge-description").textContent = challenge.description;
        document.getElementById("challenge-target").textContent = challenge.target;
        document.getElementById("challenge-action").href = challenge.url;
      }
      challengeButton.disabled = !verified || !challenge.ready;
      challengeButton.textContent = challenge.claimed ? "Défi récompensé aujourd'hui ✓"
        : !verified ? "Vérifie ton email" : challenge.ready ? "Réclamer mes 2 capsules ↗"
        : "Défi en cours";
    }
  };
  // Retain the same request ID across network failures and page reloads.
  // Storage can be disabled; the hidden field still provides in-page idempotency.
  try {
    const pending = sessionStorage.getItem(storageKey);
    if (pending && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(pending)) {
      idInput.value = pending;
      pendingRetry = true;
    }
  } catch { /* Private browsers may disable session storage. */ }
  updateButton();

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy || button.disabled) return;
    busy = true;
    button.disabled = true;
    label.textContent = "Une rencontre se prépare…";
    error.hidden = true;
    const hadResult = !result.hidden;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const started = Date.now();
    result.hidden = true;
    capsule.hidden = false;
    stage.classList.add("drawing");
    stage.classList.remove("opening", "revealed");
    stage.removeAttribute("data-rarity");
    if (status) {
      status.hidden = false;
      status.textContent = "Une lumière s'éveille…";
    }
    stage.setAttribute("aria-busy", "true");
    playSound("opening");
    try { sessionStorage.setItem(storageKey, idInput.value); } catch { /* See above. */ }
    const abort = new AbortController();
    const timeout = setTimeout(() => abort.abort(), 20000);
    pendingRetry = true;
    try {
      const response = await fetch(form.action, {
        method: "POST",
        body: new URLSearchParams(new FormData(form)),
        headers: { "Accept": "application/json" },
        credentials: "same-origin",
        signal: abort.signal,
      });
      if (response.redirected) {
        window.location.assign(response.url);
        return;
      }
      if (!response.headers.get("content-type")?.includes("application/json")) {
        throw new Error(response.status === 403
          ? "Ta session a expiré. Recharge la page pour continuer."
          : "L'archipel est momentanément indisponible. Réessaie : ton tirage ne sera pas débité deux fois.");
      }
      const data = await response.json();
      updateState(data);
      if (!response.ok && (response.status === 403 || response.status === 409)) {
        pendingRetry = false;
        try { sessionStorage.removeItem(storageKey); } catch { /* See above. */ }
      }
      if (!response.ok) throw new Error(data.error || "Le tirage n'a pas pu être effectué.");
      // The response is authoritative; never compute credits or rarity in the browser.
      document.querySelectorAll("[data-discovered]").forEach((el) => { el.textContent = data.discovered; });
      document.querySelectorAll("[data-total-draws]").forEach((el) => { el.textContent = data.total_draws; });
      const objectiveHint = document.getElementById("objective-hint");
      if (objectiveHint && typeof data.objectives_ready === "number") {
        objectiveHint.textContent = data.objectives_ready
          ? `${data.objectives_ready} récompense${data.objectives_ready > 1 ? "s" : ""} à réclamer`
          : "Des rencontres garanties à 3, 12 et 40 capsules";
      }
      const img = document.getElementById("result-image");
      img.src = data.image;
      img.alt = data.name;
      document.getElementById("result-name").textContent = data.name;
      document.getElementById("result-rarity").textContent = data.rarity_label;
      document.getElementById("result-rarity").className = `rarity ${data.rarity}`;
      document.getElementById("result-badge").textContent = data.new ? "Nouvelle découverte" : "Un compagnon de plus";
      document.getElementById("draw-heading").textContent = data.new ? "Un nouvel ami dans l'archipel." : "Les retrouvailles font aussi plaisir.";
      document.getElementById("draw-description").textContent = data.description;
      const rarity = ["common", "uncommon", "rare", "epic", "legendary", "superlegend"].includes(data.rarity)
        ? data.rarity : "common";
      result.className = `draw-result ${rarity}`;
      idInput.value = data.next_request_id;
      pendingRetry = false;
      try { sessionStorage.removeItem(storageKey); } catch { /* See above. */ }
      if (!reduced) await new Promise((resolve) => setTimeout(resolve, Math.max(0, 1300 - (Date.now() - started))));
      stage.setAttribute("data-rarity", rarity);
      stage.classList.add("opening");
      if (status) status.textContent = "L'esprit approche…";
      if (!reduced) await new Promise((resolve) => setTimeout(resolve, 750));
      capsule.hidden = true;
      result.hidden = false;
      stage.classList.add("revealed");
      result.classList.add("is-revealed");
      if (status) status.hidden = true;
      result.setAttribute("role", "status");
      result.setAttribute("aria-live", "polite");
      playSound(`reveal-${["common", "uncommon", "rare", "epic", "legendary", "superlegend"].includes(data.rarity)
        ? data.rarity : "common"}`);
    } catch (err) {
      capsule.hidden = hadResult;
      result.hidden = !hadResult;
      error.textContent = err.name === "AbortError"
        ? "La connexion prend trop de temps. Réessaie : le même identifiant protège ton crédit."
        : err.message || "Connexion interrompue. Réessaie dans un instant.";
      error.hidden = false;
      playSound("error");
    } finally {
      clearTimeout(timeout);
      stage.classList.remove("drawing");
      stage.classList.remove("opening");
      if (status) status.hidden = true;
      stage.removeAttribute("aria-busy");
      updateButton();
      busy = false;
    }
  });
})();
