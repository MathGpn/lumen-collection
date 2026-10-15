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
      let fetchUrl = url;
      let options = request;
      let response;
      for (let redirects = 0; redirects <= 5; redirects++) {
        response = await fetch(fetchUrl.href, {
          credentials: "same-origin", headers: {Accept: "text/html", "X-Lumen-Navigation": "true"},
          ...options, signal: controller.signal,
        });
        const redirect = response.headers.get("X-Lumen-Redirect");
        if (!redirect) break;
        const destination = new URL(redirect, fetchUrl.href);
        if (!eligible(destination)) { location.assign(destination.href); return false; }
        if (redirects === 5) throw new Error("redirect loop");
        fetchUrl = destination;
        // A redirect after a successful POST is a GET, never a replay of the action.
        options = {};
      }
      if (!response.ok || !response.headers.get("content-type")?.includes("text/html")) throw new Error("navigation");
      const destination = new URL(response.url || fetchUrl.href, fetchUrl.href);
      if (destination.pathname === fetchUrl.pathname && destination.search === fetchUrl.search) destination.hash = fetchUrl.hash;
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
      if (inbox) {
        const updated = page.getElementById("notifications-link");
        inbox.setAttribute("aria-label", updated.getAttribute("aria-label"));
        inbox.classList.toggle("has-unread", updated.classList.contains("has-unread"));
        document.getElementById("notifications-count").hidden = page.getElementById("notifications-count").hidden;
      }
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
    const link = event.target.closest?.("a[href]");
    if (!link || link.hasAttribute("download") || link.target && link.target !== "_self") return;
    let url;
    try { url = new URL(link.getAttribute("href"), document.baseURI); } catch { return; }
    if (!eligible(url) || url.pathname === location.pathname && url.search === location.search && url.hash) return;
    event.preventDefault(); move(url);
  });
  document.addEventListener("submit", event => {
    const form = event.target;
    if (event.defaultPrevented || !(form instanceof HTMLFormElement)) return;
    // Named controls (notably name="action") can shadow native form properties.
    const submitter = event.submitter;
    const attribute = (name, override) => submitter?.getAttribute(override) ?? form.getAttribute(name);
    if (attribute("target", "formtarget") || attribute("enctype", "formenctype") === "multipart/form-data") return;
    const method = (attribute("method", "formmethod") || "get").toLowerCase();
    if (!["get", "post"].includes(method)) return;
    let url;
    try { url = new URL(attribute("action", "formaction") || location.href, document.baseURI); } catch { return; }
    if (!eligible(url)) return;
    const body = new URLSearchParams(new FormData(form, submitter));
    event.preventDefault();
    if (method === "post") move(url, true, {method: "POST", body});
    else { url.search = body.toString(); move(url); }
  });
  window.addEventListener("popstate", () => {
    if (blocked()) { location.reload(); return; }
    move(new URL(location.href), false);
  });
})();
