/* TravelPipa panel — new booking: more services (tours / transfers) of the same client on one page. */
(function () {
  "use strict";
  var list = document.getElementById("extraList"), tpl = document.getElementById("extraTpl");
  var addBtn = document.getElementById("extraAdd"), count = document.getElementById("extraCount");
  var total = document.getElementById("id_extra-TOTAL_FORMS");
  var dataEl = document.getElementById("pricingData");
  if (!list || !tpl || !addBtn || !total) return;
  var prices = dataEl ? JSON.parse(dataEl.textContent || "{}") : {};

  function visible() {
    return Array.prototype.filter.call(list.querySelectorAll("[data-extra]"), function (b) { return !b.hidden; });
  }
  function refresh() {
    var shown = visible();
    shown.forEach(function (box, i) { box.querySelector("[data-extra-num]").textContent = i + 2; });
    var n = shown.length + 1;
    if (count) count.textContent = n > 1 ? n + " serviços" : "reserva";
  }
  function isTransfer(box) {
    var sel = box.querySelector('select[name$="-experience"]');
    var p = sel && sel.value ? prices[sel.value] : null;
    if (p) return p.transfer;
    var title = box.querySelector('input[name$="-experience_title"]');
    return /transfer|traslado/i.test(title ? title.value : "");
  }
  function toggle(box) {
    var transfer = isTransfer(box);
    var round = box.querySelector('input[name$="-round_trip"]');
    box.querySelectorAll("[data-extra-transfer]").forEach(function (el) { el.hidden = !transfer; });
    box.querySelectorAll("[data-extra-round]").forEach(function (el) { el.hidden = !(transfer && round && round.checked); });
  }
  function wire(box) {
    box.querySelectorAll("select, input").forEach(function (el) {
      el.addEventListener("change", function () { toggle(box); });
    });
    box.querySelector("[data-extra-remove]").addEventListener("click", function () {
      var del = box.querySelector('input[name$="-DELETE"]');
      if (del) del.checked = true;
      box.hidden = true;
      refresh();
    });
    var del = box.querySelector('input[name$="-DELETE"]');
    if (del && del.checked) box.hidden = true;
    toggle(box);
  }
  list.querySelectorAll("[data-extra]").forEach(wire);

  addBtn.addEventListener("click", function () {
    var index = parseInt(total.value, 10) || 0;
    if (index >= 30) return;
    var html = tpl.innerHTML.replace(/__prefix__/g, String(index));
    var holder = document.createElement("div");
    holder.innerHTML = html.trim();
    var box = holder.firstElementChild;
    // Same date as the first service, to save typing.
    var firstDate = document.getElementById("id_preferred_date");
    var date = box.querySelector('input[name$="-preferred_date"]');
    if (firstDate && date && !date.value) date.value = firstDate.value;
    list.appendChild(box);
    total.value = index + 1;
    wire(box);
    refresh();
    box.querySelector("select").focus();
  });
  refresh();
})();
