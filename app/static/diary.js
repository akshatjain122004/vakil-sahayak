// Home page diary: choosing a day shows that day's cause list. The day is kept in the address (#day-2026-12-30),
// so Back from a case returns to it. Without JavaScript every day is listed.
(function () {
  const radios = [...document.querySelectorAll('#diary input[name="day"]')];
  const panels = [...document.querySelectorAll(".daypanel")];
  const status = document.getElementById("day-status");
  const other = document.getElementById("other-cases");
  if (!radios.length) return;

  function show(day, announce) {
    panels.forEach((p) => { p.hidden = p.dataset.day !== day; });
    if (!announce) return;
    const open = panels.find((p) => !p.hidden);
    status.textContent = open.querySelector(".tally").innerText + ", " + open.querySelector("h2").innerText;
  }

  function fromAddress() {
    const day = location.hash.replace("#day-", "");
    const radio = radios.find((r) => r.value === day) || radios[0];
    radio.checked = true;
    show(radio.value, false);
    if (location.hash === "#other-cases") other.open = true;
  }

  radios.forEach((r, i) => r.addEventListener("change", () => {
    show(r.value, true);
    history.replaceState(null, "", i === 0 ? location.pathname : "#day-" + r.value);
  }));
  window.addEventListener("hashchange", fromAddress);
  window.addEventListener("pageshow", fromAddress);
  fromAddress();
})();
