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

/* Closing a service: show what the driver/guide kept while the commission is typed. */
(function () {
  "use strict";
  function num(text) {
    text = String(text || "").trim().replace("R$", "").replace(/\s/g, "");
    if (!text) return null;
    if (text.indexOf(",") >= 0) text = text.replace(/\./g, "").replace(",", ".");
    var n = parseFloat(text);
    return isNaN(n) ? null : n;
  }
  function brl(n) { return "R$ " + n.toFixed(2).replace(".", ",").replace(/\B(?=(\d{3})+(?!\d))/g, "."); }
  document.querySelectorAll(".close-form").forEach(function (form) {
    var input = form.querySelector('[name="earned"]'), hint = form.querySelector(".close-hint");
    var total = num(form.dataset.total), deposit = num(form.dataset.deposit) || 0, staff = form.dataset.staff;
    var expected = num(form.dataset.expected);
    var original = hint.textContent;
    function show() {
      var e = num(input.value);
      hint.classList.remove("text-danger");
      if (e === null || total === null) { hint.textContent = original; return; }
      if (e > total) { hint.textContent = "A comissão não pode ser maior que a venda (" + brl(total) + ")."; return; }
      var rest = e - deposit;
      hint.textContent = "Venda " + brl(total) + " − sua comissão " + brl(e) + " = " + staff + " ficou com " + brl(total - e) +
        (deposit ? (rest >= 0 ? ". Além do sinal, entram " + brl(rest) + "." : ". Você devolve " + brl(-rest) + " do sinal ao " + staff + ".") : ".") +
        (expected !== null && e < expected - 0.004 ? " Atenção: " + brl(expected - e) + " a menos que o combinado (" + brl(expected) + ")." : "");
      hint.classList.toggle("text-danger", expected !== null && e < expected - 0.004);
    }
    input.addEventListener("input", show);
    show();
  });
})();
