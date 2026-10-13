(() => {
  const init = () => {
    "use strict";
    const data = document.getElementById("refuge-companions");
    if (!data) return;
    const companions = JSON.parse(data.textContent);
    const selects = [...document.querySelectorAll('.refuge-slot-fields select')];
    const refresh = () => {
      const values = selects.map(select => select.value);
      selects.forEach((select, index) => {
        const selected = values[index];
        const elsewhere = new Set(values.filter((value, i) => i !== index && value));
        const options = [new Option("Laisser libre", "")];
        companions.forEach(companion => {
          if (!elsewhere.has(companion.value) || companion.value === selected) {
            options.push(new Option(companion.label, companion.value));
          }
        });
        select.replaceChildren(...options);
        select.value = selected;
      });
    };
    selects.forEach(select => select.addEventListener("change", refresh));
    refresh();
  };
  document.addEventListener?.("lumen:page", init);
  init();
})();
