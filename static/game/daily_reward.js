(() => {
  const init = () => {
    "use strict";
    const reward = document.getElementById("daily-reward");
    if (!reward) return;
    // One server-assigned result: animation never decides the reward.
    if (!window.matchMedia("(prefers-reduced-motion: reduce)").matches) reward.classList.add("daily-reward-animated");
    const form = reward.querySelector("form");
    form.addEventListener("submit", async (event) => {
      if (!window.fetch) return;
      event.preventDefault();
      const button = form.querySelector("button");
      button.disabled = true;
      try {
        const response = await fetch(form.action, { method: "POST", body: new URLSearchParams(new FormData(form)), headers: { Accept: "application/json" }, credentials: "same-origin" });
        if (!response.ok || response.redirected) throw new Error("retry");
        reward.remove();
      } catch {
        button.textContent = "Réessayer de fermer";
        button.disabled = false;
      }
    });
  };
  document.addEventListener?.("lumen:page", init);
  init();
})();
