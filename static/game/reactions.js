(() => {
  const init = () => {
    "use strict";
    if (!window.fetch || !window.FormData) return;
    document.querySelectorAll("[data-reactions]").forEach((group) => {
      const status = group.querySelector(".reaction-status");
      const buttons = [...group.querySelectorAll("button[data-kind]")];
      let busy = false;
      group.addEventListener("submit", async (event) => {
        const form = event.target;
        if (!(form instanceof HTMLFormElement)) return;
        event.preventDefault();
        if (busy) return;
        busy = true;
        const body = new FormData(form);
        buttons.forEach((button) => { button.disabled = true; });
        group.setAttribute("aria-busy", "true");
        status.textContent = "Enregistrement…";
        try {
          const response = await fetch(form.getAttribute("action"), {
            method: "POST", body, credentials: "same-origin",
            headers: { Accept: "application/json" },
            signal: AbortSignal.timeout(10000),
          });
          if (response.redirected) throw new Error("Reconnecte-toi pour réagir aux Échos.");
          const data = await response.json().catch(() => ({}));
          if (!response.ok) throw new Error(data.error || (response.status === 429
            ? "Patiente un peu avant de réessayer."
            : "Ta réaction n’a pas pu être enregistrée. Réessaie."));
          if (!Array.isArray(data.reactions)) throw new Error("Réponse inattendue. Recharge la page.");
          data.reactions.forEach((reaction) => {
            const button = buttons.find((item) => item.dataset.kind === reaction.kind);
            if (!button) return;
            button.setAttribute("aria-pressed", String(reaction.selected));
            button.setAttribute("aria-label", reaction.label + " : " + reaction.count + " réaction" + (reaction.count > 1 ? "s" : ""));
            button.querySelector(".reaction-count").textContent = String(reaction.count);
            button.form.elements.namedItem("action").value = reaction.selected ? "remove" : "set";
          });
          status.textContent = body.get("action") === "remove"
            ? "Ta réaction a été retirée." : "Ta réaction est enregistrée !";
        } catch (error) {
          status.textContent = error.message || "Connexion interrompue. Réessaie.";
        } finally {
          busy = false;
          buttons.forEach((button) => { button.disabled = false; });
          group.removeAttribute("aria-busy");
        }
      });
    });
  };
  document.addEventListener?.("lumen:page", init);
  init();
})();
