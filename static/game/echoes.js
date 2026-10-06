(() => {
  "use strict";
  const banner = document.getElementById("discovery-notification");
  if (!banner || !window.fetch) return;
  const message = document.getElementById("discovery-notification-text");
  const dismiss = document.getElementById("discovery-dismiss");
  let cursor = Number(banner.dataset.cursor) || 0;
  let busy = false;
  const refresh = async () => {
    if (document.hidden || busy) return;
    busy = true;
    try {
      const response = await fetch(`${banner.dataset.url}?after=${cursor}`, {
        headers: { Accept: "application/json" }, credentials: "same-origin",
        signal: AbortSignal.timeout(10000),
      });
      if (!response.ok || response.redirected) return;
      const data = await response.json();
      if (!Number.isSafeInteger(data.cursor) || !Array.isArray(data.events)) return;
      cursor = Math.max(cursor, data.cursor);
      const event = data.events.at(-1);
      if (event) {
        message.textContent = `Explorateur #${event.player} vient de découvrir ${event.name} · ${event.rarity}${data.events.length > 1 ? ` · ${data.events.length} nouvelles découvertes` : ""}`;
        banner.hidden = false;
      }
    } catch { /* A lost notification connection must not interrupt a capsule. */ }
    finally { busy = false; }
  };
  dismiss.addEventListener("click", () => { banner.hidden = true; });
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  window.addEventListener("focus", refresh);
  // Browsers suspend this timer in their back/forward cache and resume it on return.
  setInterval(refresh, 20000);
})();
