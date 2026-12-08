/* TravelPipa — sunset loader, only while a booking or a payment is being completed.
   Shown when a form or a link marked with data-loader is used (booking forms, "Pay with Pix",
   closing a service in the panel). Everything else on the site navigates without it. */
(function () {
  "use strict";
  var root = document.documentElement;
  var MAX_MS = 8000;  // never keep the overlay longer than this, whatever happens
  var timer = null;

  function hide() { root.classList.remove("tp-leaving"); }
  function show() {
    root.classList.add("tp-leaving");
    clearTimeout(timer);
    timer = setTimeout(hide, MAX_MS);
  }
  window.addEventListener("pageshow", function (e) { if (e.persisted) hide(); });  // back from Mercado Pago

  document.addEventListener("click", function (e) {
    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    var a = e.target.closest && e.target.closest("a[data-loader]");
    if (!a || a.target === "_blank") return;
    setTimeout(function () { if (!e.defaultPrevented) show(); }, 0);
  });

  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (!form.hasAttribute("data-loader") || form.target === "_blank") return;
    // Other scripts (e.g. "send only once") run first; only show it when the form really goes.
    setTimeout(function () { if (!e.defaultPrevented) show(); }, 0);
  });
})();
