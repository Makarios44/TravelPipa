/* TravelPipa panel — new/edit booking page: live total (children included), tour vs transfer fields. */
(function () {
  "use strict";

  var form = document.getElementById("manualBooking");
  var dataEl = document.getElementById("pricingData");
  if (!form || !dataEl) return;
  var prices = JSON.parse(dataEl.textContent || "{}");

  function $(id) { return document.getElementById(id); }
  var exp = $("id_experience"), title = $("id_experience_title"), adults = $("id_people");
  var agesInput = $("id_children_ages"), round = $("id_round_trip");
  var total = $("id_total_price"), deposit = $("id_deposit_received");
  var transport = $("id_with_transport"), transportBox = $("transportBox");

  function brl(n) {
    return "R$ " + n.toFixed(2).replace(".", ",").replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  }
  function num(text) {
    if (!text) return null;
    text = String(text).trim();
    if (text.indexOf(",") >= 0) text = text.replace(/\./g, "").replace(",", ".");
    var n = parseFloat(text);
    return isNaN(n) ? null : n;
  }

  // ---- children: one small age box per child, kept in sync with the text field ----------
  var kids = $("kids"), list = $("kidsList"), addBtn = $("kidAdd"), rule = $("kidsRule");
  function ages() {
    return (agesInput.value || "").split(/[,;\/\s]+/).filter(function (a) { return /^\d+$/.test(a); })
      .map(function (a) { return parseInt(a, 10); });
  }
  function syncAges() {
    var values = [];
    list.querySelectorAll("input").forEach(function (i) { if (i.value !== "") values.push(parseInt(i.value, 10)); });
    agesInput.value = values.join(", ");
    agesInput.dispatchEvent(new Event("change", { bubbles: true }));  // other services follow these children
    update();
  }
  function addKid(age) {
    var row = document.createElement("div");
    row.className = "kid";
    row.innerHTML = '<i class="bi bi-person"></i><input type="number" min="0" max="17" class="form-control form-control-sm" placeholder="idade"><span class="small muted">anos</span>' +
      '<button type="button" class="btn btn-sm btn-link text-danger" title="Remover"><i class="bi bi-x-lg"></i></button>';
    var input = row.querySelector("input");
    if (age !== undefined) input.value = age;
    input.addEventListener("input", syncAges);
    row.querySelector("button").addEventListener("click", function () { row.remove(); syncAges(); });
    list.appendChild(row);
    return input;
  }
  if (agesInput && kids) {
    agesInput.closest(".mb-3").hidden = true;
    kids.hidden = false;
    ages().forEach(function (a) { addKid(a); });
    addBtn.addEventListener("click", function () { addKid().focus(); });
  }

  // ---- transfer or tour ---------------------------------------------------------------
  var LABELS = {
    id_preferred_date: "Data do passeio",
    id_pickup_time: "Horário",
    id_pickup_place: "Local de encontro / busca",
    id_driver_amount: "Valor do guia (R$)"
  };
  var original = {};
  Object.keys(LABELS).forEach(function (id) {
    var label = form.querySelector('label[for="' + id + '"]');
    if (label) original[id] = label.firstChild.nodeValue;
  });
  var placeHelp = $("id_pickup_place_helptext"), placeHelpText = placeHelp ? placeHelp.textContent : "";
  function current() { return exp && exp.value ? prices[exp.value] : null; }
  function isTransfer() {
    var p = current();
    if (p) return p.transfer;
    return /transfer|traslado/i.test(title ? title.value : "") || (round && round.checked);
  }
  function applyMode() {
    var transfer = isTransfer();
    form.querySelectorAll('[data-only="transfer"]').forEach(function (el) { el.hidden = !transfer; });
    form.querySelectorAll('[data-only="round"]').forEach(function (el) { el.hidden = !(round && round.checked); });
    Object.keys(LABELS).forEach(function (id) {
      var label = form.querySelector('label[for="' + id + '"]');
      if (label && original[id] !== undefined) label.firstChild.nodeValue = transfer ? original[id] : LABELS[id];
    });
    if (title) title.closest(".mb-3").hidden = !!(exp && exp.value);
    var p = current();
    if (transportBox) {
      transportBox.hidden = !(p && p.transport);
      var lbl = transportBox.querySelector("label");
      if (p && p.transport && lbl && p.price !== null) {
        var base = parseFloat(p.price);
        lbl.textContent = "Buscando no hotel: " + brl(base + parseFloat(p.transport)) + " por pessoa (sem transporte: " + brl(base) + ")";
      }
      if (!(p && p.transport) && transport) transport.checked = false;
    }
    if (placeHelp) placeHelp.textContent = transfer ? placeHelpText : "Ex.: Pousada Sol, Pipa — ou ponto de encontro do passeio";
  }

  // ---- live total ---------------------------------------------------------------------
  var box = $("calcBox"), useBtn = $("calcUse");
  var auto = total && !total.value;  // fill the total by itself until the team types one
  var lastCalc = null;

  function factor(p, age) {
    if (p.free !== null && p.free !== undefined && age <= p.free) return 0;
    if (p.half !== null && p.half !== undefined && age <= p.half) return 0.5;
    return 1;
  }
  // Price seasons: the season covering the date typed changes the table (transfers) or the price (tours).
  function seasonFor(p) {
    var dateEl = $("id_preferred_date"), day = dateEl ? dateEl.value : "";
    if (!p || !p.seasons || !day) return null;
    for (var i = p.seasons.length - 1; i >= 0; i--) {
      if (p.seasons[i].from <= day && day <= p.seasons[i].to) return p.seasons[i];
    }
    return null;
  }
  function calc() {
    var base = current(), season = seasonFor(base), p = base;
    if (season) {
      p = Object.assign({}, base);
      if (season.ow) { p.ow = season.ow; p.rt = season.rt; }
      if (season.price !== null && season.price !== undefined) p.price = season.price;
    }
    var r = calcWith(p);
    if (season && r.total !== null) r.detail = (r.detail ? r.detail + " · " : "") + "temporada: " + season.name;
    return r;
  }
  function calcWith(p) {
    var a = parseInt(adults.value, 10) || 0, kidsAges = ages(), people = a + kidsAges.length;
    if (!p || !people) return { total: null, detail: p ? "" : "Outro serviço: digite o valor combinado." };
    if (p.transfer) {
      var table = round && round.checked ? p.rt : p.ow;
      var v = table ? table[String(people)] : null;
      if (v === null || v === undefined) return { total: null, detail: "Grupo grande ou sem tabela: valor sob consulta." };
      return { total: parseFloat(v), detail: people + " pessoa" + (people > 1 ? "s" : "") + (round && round.checked ? ", ida e volta" : ", só ida") };
    }
    if (p.price === null) return { total: null, detail: "Experiência sem preço: digite o valor combinado." };
    var price = parseFloat(p.price);
    if (p.transport && transport && transport.checked) price += parseFloat(p.transport);
    if (p.unit === "group") return { total: price, detail: "valor do grupo" };
    if (p.unit === "vehicle") {
      var n = p.ppv ? Math.ceil(people / p.ppv) : 1;
      return { total: price * n, detail: n + " veículo" + (n > 1 ? "s" : "") + " × " + brl(price) };
    }
    var sum = price * a, parts = a ? [a + " adulto" + (a > 1 ? "s" : "") + " × " + brl(price)] : [];
    kidsAges.forEach(function (age) {
      var c = Math.round(price * factor(p, age) * 100) / 100;
      sum += c;
      parts.push("criança " + age + " ano" + (age === 1 ? "" : "s") + ": " + (c ? brl(c) : "grátis"));
    });
    return { total: sum, detail: parts.join(" + ") };
  }
  function ruleText(p) {
    if (!p || p.transfer || p.unit !== "person") return p && !p.transfer ? "Crianças contam como pessoas (preço por " + (p.unit === "vehicle" ? "veículo" : "grupo") + ")." : "";
    var bits = [];
    if (p.free !== null && p.free !== undefined) bits.push("até " + p.free + " anos não paga");
    if (p.half !== null && p.half !== undefined) bits.push("até " + p.half + " anos paga metade");
    return bits.length ? "Neste passeio: " + bits.join(", ") + "." : "Neste passeio criança paga inteira.";
  }
  function update() {
    applyMode();
    var p = current(), r = calc();
    lastCalc = r.total;
    if (rule) rule.textContent = ruleText(p);
    if (!box) return;
    box.hidden = false;
    $("calcTotal").textContent = r.total === null ? "—" : brl(r.total);
    $("calcDetail").textContent = r.detail || "";
    if (auto && r.total !== null) total.value = r.total.toFixed(2);
    var t = num(total.value), d = num(deposit ? deposit.value : null) || 0;
    useBtn.hidden = r.total === null || (t !== null && Math.abs(t - r.total) < 0.005);
    $("calcDeposit").textContent = "− " + brl(d);
    $("calcDue").textContent = t === null ? "—" : brl(Math.max(t - d, 0));
    var hints = [];
    if (p && p.starting && !p.transfer) hints.push("Preço “a partir de”: confira o valor.");
    if (t !== null && !d) {
      var people = (parseInt(adults.value, 10) || 0) + ages().length, c = null;
      if (p && p.cpp) c = parseFloat(p.cpp) * people;
      else if (p && p.cfix) {
        var f = parseFloat(p.cfix);
        c = p.transfer ? f * (round && round.checked ? 2 : 1) : (p.unit === "vehicle" && p.ppv ? f * Math.ceil(people / p.ppv) : f);
      }
      hints.push(c !== null ? "Sinal = sua comissão: " + brl(Math.min(c, t)) + "." : "Sinal sugerido (10%, sem comissão cadastrada): " + brl(Math.round(t * 10) / 100) + ".");
    }
    $("calcHint").textContent = hints.join(" ");
  }

  if (total) total.addEventListener("input", function () { auto = !total.value; update(); });
  if (useBtn) useBtn.addEventListener("click", function () {
    if (lastCalc === null) return;
    total.value = lastCalc.toFixed(2);
    auto = true;
    update();
  });
  [exp, adults, round, deposit, title, transport, $("id_preferred_date")].forEach(function (el) {
    if (!el) return;
    el.addEventListener("input", update);
    el.addEventListener("change", update);
  });
  update();
})();
