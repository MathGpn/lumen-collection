(() => {
  const init = () => {
    "use strict";
    const form = document.getElementById("refuge-visit-form");
    if (!form || !window.fetch || form.querySelector("button").disabled) return;
    let started = false;
    const record = () => {
      if (document.hidden || started) return;
      started = true;
      fetch(form.action, {
        method: "POST", body: new URLSearchParams(new FormData(form)),
        headers: { Accept: "application/json" }, credentials: "same-origin",
      }).then(response => {
        if (!response.ok || response.redirected) return;
        form.hidden = true;
        document.getElementById("visit-status").textContent = "Visite enregistrée pour aujourd'hui ✓";
      }).catch(() => { /* The visible form can still record the visit. */ });
    };
    document.addEventListener("visibilitychange", record, {signal: window.LumenPageSignal});
    record();
  };
  document.addEventListener?.("lumen:page", init);
  init();
})();
