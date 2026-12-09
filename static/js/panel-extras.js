/* TravelPipa panel — new booking with many services (tours and transfers) of the same client.
   - "Adicionar serviço" starts the next service from the previous one: same people, same date and the
     pick-up is where the previous one dropped off (an itinerary is typed leg after leg).
   - "Duplicar" copies a service as it is.
   - People and children typed in service 1 follow into every service until changed there.
   - "Resumo do pacote" lists every service and adds up the package total as you type. */
(function () {
  "use strict";
  var list = document.getElementById("extraList"), tpl = document.getElementById("extraTpl");
  var addBtn = document.getElementById("extraAdd"), count = document.getElementById("extraCount");
  var total = document.getElementById("id_extra-TOTAL_FORMS");
  var dataEl = document.getElementById("pricingData");
  if (!list || !tpl || !addBtn || !total) return;
  var prices = dataEl ? JSON.parse(dataEl.textContent || "{}") : {};
  var $ = function (id) { return document.getElementById(id); };
  var FIELDS = ["experience", "experience_title", "preferred_date", "pickup_time", "people", "children_ages",
                "round_trip", "return_date", "return_time", "pickup_place", "dropoff_place", "flight_number",
                "total_price", "deposit_received", "driver_amount", "notes"];

  // ---------- helpers ----------
  function field(box, name) { return box ? box.querySelector('[name$="-' + name + '"]') : null; }
  function mainField(name) { return $("id_" + name); }
  function get(el) { return !el ? "" : (el.type === "checkbox" ? el.checked : el.value); }
  function set(el, v) { if (!el) return; if (el.type === "checkbox") el.checked = !!v; else el.value = v == null ? "" : v; }
  function visible() {
    return Array.prototype.filter.call(list.querySelectorAll("[data-extra]"), function (b) { return !b.hidden; });
  }
  // A service as plain values: the first one comes from the main form, the others from their boxes.
  function values(box) {
    var out = {};
    FIELDS.forEach(function (n) { out[n] = get(box ? field(box, n) : mainField(n)); });
    return out;
  }
  function money(n) { return "R$ " + n.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }
  function num(v) {
    v = String(v || "").trim();
    if (!v) return null;
    if (v.indexOf(",") >= 0) v = v.replace(/\./g, "").replace(",", ".");
    else if (/^\d{1,3}(\.\d{3})+$/.test(v)) v = v.replace(/\./g, "");
    var n = parseFloat(v);
    return isNaN(n) ? null : n;
  }
  function titleOf(v, box) {
    var sel = box ? field(box, "experience") : mainField("experience");
    if (sel && sel.value && sel.selectedOptions && sel.selectedOptions[0]) return sel.selectedOptions[0].textContent.trim();
    return (v.experience_title || "").trim() || "Serviço sem nome";
  }
  function isTransfer(box) {
    var sel = field(box, "experience");
    var p = sel && sel.value ? prices[sel.value] : null;
    if (p) return p.transfer;
    var title = field(box, "experience_title");
    return /transfer|traslado|aeroporto|→|->/i.test(title ? title.value : "");
  }

  // ---------- show / hide transfer fields ----------
  function toggle(box) {
    var transfer = isTransfer(box), round = field(box, "round_trip");
    box.querySelectorAll("[data-extra-transfer]").forEach(function (el) { el.hidden = !transfer; });
    box.querySelectorAll("[data-extra-round]").forEach(function (el) { el.hidden = !(transfer && round && round.checked); });
  }

  // ---------- people follow service 1 ----------
  function follow(box) {
    ["people", "children_ages"].forEach(function (n) {
      var el = field(box, n);
      if (el && el.dataset.follow !== "0") set(el, get(mainField(n)));
    });
  }
  ["people", "children_ages"].forEach(function (n) {
    var el = mainField(n);
    if (!el) return;
    ["input", "change"].forEach(function (ev) {
      el.addEventListener(ev, function () { visible().forEach(follow); summary(); });
    });
  });
  // (The children widget of service 1 fires "change" on its hidden field when it writes it.)

  // ---------- summary ----------
  var sumBox = $("pkgSummary"), sumList = $("pkgList"), sumTotal = $("pkgTotal"), sumNote = $("pkgNote");
  function summary() {
    var boxes = visible(), n = boxes.length + 1;
    boxes.forEach(function (box, i) { box.querySelector("[data-extra-num]").textContent = i + 2; });
    if (count) count.textContent = n > 1 ? n + " serviços" : "reserva";
    if (sumBox) sumBox.hidden = n < 2;
    var rows = [{ v: values(null), box: null }].concat(boxes.map(function (b) { return { v: values(b), box: b }; }));
    var sum = 0, blanks = 0;
    if (sumList) sumList.innerHTML = "";
    rows.forEach(function (r) {
      var head = r.box ? r.box.querySelector("[data-svc-line]") : document.querySelector("[data-svc-main] [data-svc-line]");
      var li = document.createElement("li");
      var d = r.v.preferred_date ? r.v.preferred_date.split("-").reverse().slice(0, 2).join("/") : "sem data";
      var t = r.v.pickup_time ? " " + r.v.pickup_time : "";
      var price = num(r.v.total_price);
      if (price == null) blanks += 1; else sum += price;
      var name = document.createElement("span"); name.className = "pkg-name"; name.textContent = titleOf(r.v, r.box);
      var meta = document.createElement("span"); meta.className = "pkg-meta"; var kids = String(r.v.children_ages || "").split(/[,;\/\s]+/).filter(function (x) { return /^\d+$/.test(x); }).length;
      var adults = parseInt(r.v.people, 10) || 0;
      meta.textContent = d + t + " · " + adults + " adulto" + (adults === 1 ? "" : "s") + (kids ? " + " + kids + " criança" + (kids === 1 ? "" : "s") : "");
      var val = document.createElement("strong"); val.textContent = price == null ? "calcular" : money(price);
      if (head) head.textContent = titleOf(r.v, r.box) + " · " + meta.textContent + " · " + (price == null ? "valor a calcular" : money(price));
      li.appendChild(name); li.appendChild(val); li.appendChild(meta);
      if (sumList) sumList.appendChild(li);
    });
    if (sumTotal) sumTotal.textContent = money(sum) + (blanks ? " +" : "");
    if (sumNote) sumNote.textContent = blanks ? (blanks + " serviço(s) sem valor: o site calcula pela tabela ao salvar.") : "";
  }

  // ---------- add / duplicate / remove ----------
  function newBox(from, chain) {
    var index = parseInt(total.value, 10) || 0;
    if (index >= 30) return null;
    var holder = document.createElement("div");
    holder.innerHTML = tpl.innerHTML.replace(/__prefix__/g, String(index)).trim();
    var box = holder.firstElementChild;
    list.appendChild(box);
    total.value = index + 1;
    if (from) {
      FIELDS.forEach(function (n) { if (n !== "total_price" && n !== "deposit_received" && n !== "driver_amount" && n !== "notes") set(field(box, n), from[n]); });
      if (chain) {  // next leg of the itinerary: starts where the previous one ended, new times and flight
        set(field(box, "pickup_place"), from.dropoff_place || "");
        ["dropoff_place", "pickup_time", "flight_number", "return_date", "return_time"].forEach(function (n) { set(field(box, n), ""); });
        set(field(box, "round_trip"), false);
      } else {
        set(field(box, "total_price"), from.total_price); set(field(box, "driver_amount"), from.driver_amount);
        set(field(box, "deposit_received"), "");  // a copied service has not been paid yet
      }
    }
    // People keep following service 1 unless they differ from it.
    ["people", "children_ages"].forEach(function (n) {
      var el = field(box, n);
      if (el && String(get(el)) !== String(get(mainField(n)))) el.dataset.follow = "0";
    });
    wire(box);
    openOnly(box);
    summary();
    return box;
  }

  function openOnly(box) {
    document.querySelectorAll("details.svc-acc").forEach(function (d) { d.open = d === box; });
  }
  document.querySelectorAll("details.svc-acc").forEach(function (d) {
    d.addEventListener("toggle", function () {
      if (d.open) document.querySelectorAll("details.svc-acc").forEach(function (o) { if (o !== d) o.open = false; });
    });
  });

  function wire(box) {
    box.addEventListener("toggle", function () {
      if (box.open) document.querySelectorAll("details.svc-acc").forEach(function (o) { if (o !== box) o.open = false; });
    });
    box.querySelectorAll("select, input, textarea").forEach(function (el) {
      el.addEventListener("input", function () {
        if (el.name && /-(people|children_ages)$/.test(el.name)) el.dataset.follow = "0";
        summary();
      });
      el.addEventListener("change", function () { toggle(box); summary(); });
    });
    box.querySelector("[data-extra-remove]").addEventListener("click", function () {
      var del = field(box, "DELETE");
      if (del) del.checked = true;
      box.hidden = true;
      summary();
    });
    box.querySelector("[data-extra-copy]").addEventListener("click", function () {
      var copy = newBox(values(box), false);
      if (copy) copy.scrollIntoView({ behavior: "smooth", block: "start" });
    });
    var del = field(box, "DELETE");
    if (del && del.checked) box.hidden = true;
    toggle(box);
  }
  list.querySelectorAll("[data-extra]").forEach(wire);
  var withError = document.querySelector("details.svc-acc .is-invalid, details.svc-acc .alert-danger");
  if (withError) openOnly(withError.closest("details.svc-acc"));

  addBtn.addEventListener("click", function () {
    var boxes = visible();
    var last = boxes.length ? values(boxes[boxes.length - 1]) : values(null);
    var box = newBox(last, true);
    if (box) { box.scrollIntoView({ behavior: "smooth", block: "start" }); (field(box, "experience_title") || box.querySelector("select")).focus({ preventScroll: true }); }
  });
  document.getElementById("manualBooking").addEventListener("input", function (e) {
    if (e.target.name && e.target.name.indexOf("extra-") !== 0) summary();
  });
  document.getElementById("manualBooking").addEventListener("change", function (e) {
    if (e.target.name && e.target.name.indexOf("extra-") !== 0) summary();
  });
  summary();
})();
