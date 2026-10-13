(() => {
  const init = () => {
    "use strict";
    document.querySelectorAll(".quick-sale form").forEach((form) => {
      const input = form.elements.quantity;
      const total = form.querySelector(".sale-total");
      const update = () => {
        const quantity = Number(input.value);
        total.textContent = Number.isInteger(quantity) && quantity >= 1 && quantity <= Number(input.max)
          ? "Total : " + (quantity * Number(form.dataset.unitPrice)) + " crédits · " + (Number(form.dataset.count) - quantity) + " exemplaire(s) conservé(s)"
          : "Choisis une quantité entre 1 et " + input.max + ".";
      };
      input.addEventListener("input", update); update();
      form.addEventListener("submit", () => { form.querySelector("button").disabled = true; });
    });
  };
  document.addEventListener?.("lumen:page", init);
  init();
})();
