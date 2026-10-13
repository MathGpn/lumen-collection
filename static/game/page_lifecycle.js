(() => {
  let controller = new AbortController();
  window.LumenPageSignal = controller.signal;
  document.addEventListener("lumen:before-page", () => {
    controller.abort(); controller = new AbortController();
    window.LumenPageSignal = controller.signal;
  });
})();
