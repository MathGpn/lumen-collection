(() => {
  "use strict";
  if (!window.fetch || !window.history?.pushState || !window.AbortController) return;
  let pending = null;
  let submitting = false;
  const blocked = () => window.LumenReveal?.busy || window.LumenWeeklyOpening || document.getElementById("draw-stage")?.classList.contains("drawing");
  const eligible = (url) => url.origin === location.origin && !url.pathname.startsWith("/admin/") && !url.pathname.startsWith("/compte/") && !url.pathname.startsWith("/health/") && !url.pathname.startsWith("/static/");
  const move = async (url, push = true, request = {}) => {
    if (blocked() || submitting) return false;
    submitting = request.method === "POST";
    pending?.abort(); const controller = new AbortController(); pending = controller;
    let timedOut = false;
    const timeout = setTimeout(() => { timedOut = true; controller.abort(); }, 20000);
    const main = document.getElementById("main"); main.setAttribute("aria-busy", "true"); main.inert = true;
    try {
      const response = await fetch(url.href, {credentials: "same-origin", headers: {Accept: "text/html"}, ...request, signal: controller.signal});
      if (!response.ok || !response.headers.get("content-type")?.includes("text/html")) throw new Error("navigation");
      const destination = new URL(response.url || url.href);
      const page = new DOMParser().parseFromString(await response.text(), "text/html");
      const content = page.getElementById("main");
      if (!content || page.body.dataset.player !== document.body.dataset.player || !eligible(destination)) {
        location.assign(destination.href); return false;
      }
      if (destination.pathname === location.pathname) {
        main.querySelectorAll("details[id][open]").forEach(details => {
          const replacement = content.querySelector("#" + CSS.escape(details.id));
          if (replacement) replacement.open = true;
        });
      }
      document.dispatchEvent(new CustomEvent("lumen:before-page"));
      main.replaceWith(content); document.title = page.title;
      document.querySelector(".main-nav").replaceChildren(...page.querySelector(".main-nav").childNodes);
      for (const selector of ["[data-balance]", "[data-market-balance]", "#notifications-count"]) {
        const value = page.querySelector(selector)?.textContent;
        if (value != null) document.querySelectorAll(selector).forEach(el => { el.textContent = value; });
      }
      const inbox = document.getElementById("notifications-link");
      if (inbox) inbox.setAttribute("aria-label", page.getElementById("notifications-link").getAttribute("aria-label"));
      if (push && destination.href !== location.href) history.pushState({}, "", destination.href);
      document.dispatchEvent(new CustomEvent("lumen:page"));
      const anchor = destination.hash && document.getElementById(decodeURIComponent(destination.hash.slice(1)));
      if (anchor) anchor.scrollIntoView(); else window.scrollTo({top: 0, behavior: "instant"});
      content.focus({preventScroll: true});
      return true;
    } catch (error) {
      if (timedOut || error.name !== "AbortError") location.assign(request.method === "POST" ? location.href : url.href);
      return false;
    } finally {
      clearTimeout(timeout);
      main.inert = false; main.removeAttribute("aria-busy"); if (pending === controller) { pending = null; submitting = false; }
    }
  };
  document.addEventListener("click", event => {
    if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const link = event.target.closest("a[href]");
    if (!link || link.hasAttribute("download") || link.target && link.target !== "_self") return;
    const url = new URL(link.href);
    if (!eligible(url) || url.pathname === location.pathname && url.search === location.search && url.hash) return;
    event.preventDefault(); move(url);
  });
  document.addEventListener("submit", event => {
    const form = event.target;
    if (event.defaultPrevented || form.target || form.enctype === "multipart/form-data") return;
    const url = new URL(form.action);
    if (!eligible(url)) return;
    const body = new URLSearchParams(new FormData(form, event.submitter));
    event.preventDefault();
    if (form.method.toLowerCase() === "post") move(url, true, {method: "POST", body});
    else { url.search = body.toString(); move(url); }
  });
  window.addEventListener("popstate", () => {
    if (blocked()) { location.reload(); return; }
    move(new URL(location.href), false);
  });
})();
