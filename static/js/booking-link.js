/* Booking link page: the deposit and balance follow the people (and round trip) the customer picks. */
(function () {
  "use strict";
  var data = document.getElementById("linkDeposits");
  var form = document.getElementById("linkForm");
  if (!data || !form) return;
  var table = JSON.parse(data.textContent || "{}");
  var people = form.querySelector('[name="people"]');
  function isRound() {
    var picked = form.querySelector('[name="round_trip"]:checked');
    return !!picked && picked.value === "round";
  }
  var returnRow = form.querySelector("[data-return]");
  function show(id, on) { var el = document.getElementById(id); if (el) el.hidden = !on; }
  function update() {
    if (returnRow) returnRow.hidden = !isRound();
    var n = Math.max(1, Math.min(parseInt(people.value, 10) || 1, 20));
    var row = table[n + "-" + (isRound() ? 1 : 0)];
    if (!row) return;
    document.getElementById("linkDep").textContent = row.dep;
    document.getElementById("linkDue").textContent = row.due;
    show("linkDepRow", !!row.dep); show("linkDueRow", !!row.dep); show("linkNoDep", !row.dep);
  }
  people.addEventListener("input", update);
  form.querySelectorAll('[name="round_trip"]').forEach(function (r) { r.addEventListener("change", update); });
  // Airport transfers: "flight arrival" when coming from the airport, "flight departure" when going there.
  var time = form.querySelector('[name="pickup_time"]');
  var timeLabel = time ? form.querySelector('label[for="' + time.id + '"]') : null;
  function relabel() {
    var picked = form.querySelector('[name="direction"]:checked');
    if (!picked || !timeLabel || !time.dataset.labelAb) return;
    timeLabel.firstChild.nodeValue = picked.value === "ab" ? time.dataset.labelAb : time.dataset.labelBa;
  }
  form.querySelectorAll('[name="direction"]').forEach(function (r) { r.addEventListener("change", relabel); });
  relabel();
  update();
})();
