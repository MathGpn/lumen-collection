(() => {
  "use strict";
  const link = document.getElementById("notifications-link");
  if (!link || !window.fetch) return;
  let busy = false;
  const refresh = async () => {
    if (document.hidden || busy) return;
    busy = true;
    try {
      const response = await fetch(link.dataset.url, {
        credentials: "same-origin", headers: { Accept: "application/json" },
        signal: AbortSignal.timeout(10000),
      });
      if (!response.ok || response.redirected) return;
      const data = await response.json();
      if (!Number.isSafeInteger(data.unread) || data.unread < 0) return;
      const badge = document.getElementById("notifications-count");
      badge.textContent = data.unread;
      badge.hidden = data.unread === 0;
      link.classList.toggle("has-unread", data.unread > 0);
      link.setAttribute("aria-label", `Notifications : ${data.unread} non lues`);
    } catch { /* Keep the inbox accessible while offline. */ }
    finally { busy = false; }
  };
  setInterval(refresh, 20000);
  window.addEventListener("focus", refresh);
  document.addEventListener("visibilitychange", refresh);
  refresh();
})();
