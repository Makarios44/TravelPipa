/* TravelPipa — sunset loader.
   Loaded in <head> (not deferred) so the page knows it is loading before anything paints.
   The overlay only becomes visible after a short delay (CSS), so fast pages never show it. */
(function () {
  "use strict";
  var root = document.documentElement;
  var MAX_MS = 6000;  // never keep the overlay longer than this, whatever happens
  root.classList.add("tp-loading");

  function done() { root.classList.remove("tp-loading", "tp-leaving"); }
  window.addEventListener("load", done);
  window.addEventListener("pageshow", function (e) { if (e.persisted) done(); });  // back/forward cache
  setTimeout(done, MAX_MS);

  function leaving() {
    root.classList.add("tp-leaving");
    setTimeout(function () { root.classList.remove("tp-leaving"); }, MAX_MS);
  }

  document.addEventListener("click", function (e) {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    var a = e.target.closest && e.target.closest("a[href]");
    if (!a || a.target === "_blank" || a.hasAttribute("download") || a.hasAttribute("data-no-loader")) return;
    var url;
    try { url = new URL(a.href, location.href); } catch (err) { return; }
    if (url.origin !== location.origin) return;  // WhatsApp, Mercado Pago, maps...
    if (url.pathname === location.pathname && url.search === location.search && url.hash) return;  // same page
    if (/\.(pdf|png|jpe?g|zip)$/i.test(url.pathname) || url.searchParams.get("formato") === "pdf") return;
    leaving();
  });

  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (e.defaultPrevented || form.target === "_blank" || form.hasAttribute("data-no-loader")) return;
    // Let validation run first: only show the sunset when the browser will really submit.
    setTimeout(function () { if (!e.defaultPrevented) leaving(); }, 0);
  });
})();
