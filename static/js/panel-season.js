/* Season grid: fill a whole column, a range of people, or one box; normal prices shown faded. */
(function () {
  "use strict";
  var grid = document.getElementById("seasonGrid");
  if (!grid) return;
  var normal = JSON.parse(document.getElementById("normalPrices").textContent || "{}");
  var expSelect = document.getElementById("id_experience");
  var tourPrice = document.getElementById("tourPrice");
  var rows = Array.prototype.slice.call(grid.querySelectorAll("tbody tr[data-row]"));

  function cell(tr, col) { return tr.querySelector('[data-col="' + col + '"]'); }

  function refresh() {
    var id = expSelect ? expSelect.value : "";
    var isTransfer = Object.prototype.hasOwnProperty.call(normal, id);
    grid.hidden = !isTransfer;
    if (tourPrice) tourPrice.hidden = isTransfer;
    var base = normal[id] || {};
    rows.forEach(function (tr) {
      var n = tr.getAttribute("data-row"), b = base[n];
      var ow = cell(tr, "ow"), rt = cell(tr, "rt");
      ow.placeholder = b ? b.ow : "orçamento";
      rt.placeholder = ow.value ? ow.value : (b ? b.rt : "");
      tr.classList.toggle("grid-filled", !!ow.value);
    });
  }

  function set(tr, col, value) {
    var el = cell(tr, col);
    if (el) el.value = value;
  }

  grid.querySelectorAll("[data-fill-col]").forEach(function (input) {
    var apply = function () {
      var col = input.getAttribute("data-fill-col");
      if (input.value === "") return;
      rows.forEach(function (tr) { set(tr, col, input.value); });
      refresh();
    };
    input.addEventListener("change", apply);
    if (input.tagName === "INPUT") input.addEventListener("input", apply);
  });

  document.getElementById("fillApply").addEventListener("click", function () {
    var from = parseInt(document.getElementById("fillFrom").value, 10) || 1;
    var to = parseInt(document.getElementById("fillTo").value, 10) || from;
    var ow = document.getElementById("fillOw").value, rt = document.getElementById("fillRt").value;
    var cars = document.getElementById("fillCars").value;
    rows.forEach(function (tr) {
      var n = parseInt(tr.getAttribute("data-row"), 10);
      if (n < Math.min(from, to) || n > Math.max(from, to)) return;
      if (ow !== "") set(tr, "ow", ow);
      if (rt !== "") set(tr, "rt", rt);
      if (cars !== "") set(tr, "cars", cars);
    });
    document.getElementById("fillFrom").value = Math.max(from, to) + 1;
    document.getElementById("fillTo").value = Math.max(from, to) + 1;
    refresh();
  });

  document.getElementById("gridClear").addEventListener("click", function () {
    rows.forEach(function (tr) { set(tr, "ow", ""); set(tr, "rt", ""); set(tr, "cars", "1"); });
    refresh();
  });

  grid.addEventListener("input", refresh);
  if (expSelect) expSelect.addEventListener("change", refresh);
  refresh();
})();
