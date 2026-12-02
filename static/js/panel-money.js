/* Booking page: typing the commission fills what the driver/guide keeps, and the other way round. */
(function () {
  "use strict";
  function num(text) {
    text = String(text || "").trim().replace("R$", "").replace(/\s/g, "");
    if (!text) return null;
    if (text.indexOf(",") >= 0) text = text.replace(/\./g, "").replace(",", ".");
    var n = parseFloat(text);
    return isNaN(n) ? null : n;
  }
  function fmt(n) { return n.toFixed(2).replace(".", ","); }
  document.querySelectorAll(".money-form").forEach(function (form) {
    var total = form.querySelector('[data-m="total"]');
    var commission = form.querySelector('[data-m="commission"]');
    var partner = form.querySelector('[data-m="partner"]');
    if (!total || !commission || !partner) return;
    var last = "commission";  // which one the team typed last decides the other
    function sync() {
      var t = num(total.value);
      if (t === null) return;
      if (last === "commission") {
        var c = num(commission.value);
        partner.value = c === null ? "" : fmt(Math.max(t - c, 0));
      } else {
        var p = num(partner.value);
        commission.value = p === null ? "" : fmt(Math.max(t - p, 0));
      }
    }
    commission.addEventListener("input", function () { last = "commission"; sync(); });
    partner.addEventListener("input", function () { last = "partner"; sync(); });
    total.addEventListener("input", sync);
  });
})();
