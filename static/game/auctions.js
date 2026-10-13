(() => {
  const init = () => {
    "use strict";
    const grid = document.getElementById("auction-grid");
    if (!grid || !window.fetch) return;
    const cards = Array.from(grid.querySelectorAll("[data-auction-id]"));
    if (!cards.length) return;
    let serverTime = Date.parse(grid.dataset.serverTime);
    let syncedAt = performance.now();
    let syncing = false;
    let resync = false;
    let timer;
    let active = true;
    window.LumenPageSignal?.addEventListener("abort", () => { active = false; clearInterval(timer); clearInterval(poll); }, {once: true});
    const now = () => serverTime + performance.now() - syncedAt;
    const clock = (milliseconds) => {
      const seconds = Math.max(0, Math.ceil(milliseconds / 1000));
      return [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60].map(n => String(n).padStart(2, "0")).join(":");
    };
    const disable = (card) => card.querySelectorAll("form button, form input").forEach(el => { el.disabled = true; });
    const tick = () => {
      cards.forEach(card => {
        if (card.dataset.finished === "true") return;
        const left = Date.parse(card.dataset.endsAt) - now();
        const counter = card.querySelector(".auction-countdown");
        counter.hidden = false; counter.textContent = left > 0 ? clock(left) : "Terminée · vérification…";
        counter.classList.toggle("ending-soon", left > 0 && left <= 60000);
        if (left <= 0) {
          disable(card);
          if (!card.dataset.expiryChecked) { card.dataset.expiryChecked = "true"; sync(); }
        }
      });
    };
    const sync = async () => {
      if (!active || document.hidden) return;
      if (syncing) { resync = true; return; }
      syncing = true;
      const started = performance.now();
      try {
        const response = await fetch(grid.dataset.url + "?ids=" + cards.map(c => c.dataset.auctionId).join(","), {headers: {Accept: "application/json"}, credentials: "same-origin"});
        if (!response.ok || response.redirected) return;
        const data = await response.json();
        if (!active) return;
        serverTime = Date.parse(data.server_time) + (performance.now() - started) / 2; syncedAt = performance.now();
        const states = new Map(data.auctions.map(a => [String(a.id), a]));
        cards.forEach(card => {
          const state = states.get(card.dataset.auctionId);
          if (!state || state.status !== "active") {
            card.dataset.finished = "true"; disable(card);
            card.querySelector(".auction-countdown").textContent = state?.label || "Annonce indisponible";
            card.querySelector(".auction-countdown").hidden = false;
            card.querySelector(".auction-countdown").classList.remove("ending-soon");
          }
          if (!state) return;
          card.dataset.endsAt = state.ends_at;
          card.querySelector("[data-auction-status]").textContent = state.label;
          card.querySelector("[data-auction-price]").textContent = state.price + " crédits";
          const bidder = card.querySelector("[data-auction-bidder]");
          bidder.textContent = state.leading ? "Tu as la meilleure offre." : state.bidder ? "Meilleure offre : " + state.bidder : "";
          const input = card.querySelector(".bid-form input[name=amount]");
          if (input) {
            input.min = state.minimum; input.max = state.bid_maximum;
            card.querySelector("[data-bid-label]").textContent = "Mon offre (minimum " + state.minimum + ")";
            if (document.activeElement !== input && (Number(input.value) < state.minimum || Number(input.value) > state.bid_maximum)) input.value = state.minimum;
            if (state.minimum > state.bid_maximum) { input.disabled = true; card.querySelector(".bid-form button").disabled = true; }
          }
          if (state.bidder) card.querySelectorAll("form[action$='/annuler/']").forEach(form => { form.hidden = true; });
        });
        document.querySelectorAll("[data-market-balance]").forEach(el => { el.textContent = data.market_balance; });
        tick();
      } catch { /* The countdown remains visible; server-side mutations validate the deadline. */ }
      finally {
        syncing = false;
        if (active && resync) { resync = false; sync(); }
      }
    };
    const start = () => {
      clearInterval(timer);
      if (!document.hidden) { sync(); timer = setInterval(tick, 1000); }
    };
    document.addEventListener("visibilitychange", start, {signal: window.LumenPageSignal});
    window.addEventListener("pageshow", start, {signal: window.LumenPageSignal});
    const poll = setInterval(() => { if (!document.hidden) sync(); }, 15000);
    tick(); start();
  };
  document.addEventListener?.("lumen:page", init);
  init();
})();
