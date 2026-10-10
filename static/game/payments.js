(() => {
  "use strict";
  const panel = document.getElementById("payment-result");
  if (!panel || panel.dataset.status !== "pending") return;
  const deadline = Date.now() + 60000;
  const messages = {
    credited: "Les crédits sont disponibles ! Ton pack a été ajouté à ton portefeuille.",
    expired: "La session de paiement a expiré. Aucun crédit n’a été attribué pour cet achat.",
    review: "Cet achat doit être vérifié par l’équipe. Aucun nouvel achat n’est nécessaire.",
  };
  const poll = async () => {
    if (Date.now() >= deadline) {
      document.getElementById("payment-message").textContent = "La confirmation prend un peu de temps. Tu peux vérifier à nouveau ; aucun nouvel achat n’est nécessaire.";
      return;
    }
    try {
      const response = await fetch(panel.dataset.statusUrl, {
        credentials: "same-origin", headers: { "Accept": "application/json" },
        signal: AbortSignal.timeout(5000),
      });
      if (!response.ok || !response.headers.get("content-type")?.includes("application/json")) return;
      const data = await response.json();
      if (Object.hasOwn(messages, data.status)) {
        document.getElementById("payment-message").textContent = messages[data.status];
        document.getElementById("payment-balance").textContent = data.market_balance;
        document.querySelectorAll("[data-market-balance]").forEach(el => { el.textContent = data.market_balance; });
        document.getElementById("payment-resume")?.setAttribute("hidden", "");
        document.getElementById("payment-check-again")?.setAttribute("hidden", "");
        return;
      }
    } catch { /* The manual check remains available when the network is lost. */ }
    setTimeout(poll, 2000);
  };
  setTimeout(poll, 2000);
})();
