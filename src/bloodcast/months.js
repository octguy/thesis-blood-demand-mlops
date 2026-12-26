// The list of all months: a row or the list tells Streamlit which month to open. Texts and numbers come from months.py.
let wanted = null; // the month just picked: its days come into view once they are drawn
let timer = 0;
for (const own of ["wheel", "touchmove", "keydown", "pointerdown"]) document.addEventListener(own, () => { wanted = null; }, { passive: true, capture: true });

export default function ({ data, parentElement, setTriggerValue }) {
  const body = parentElement.querySelector("tbody"), list = parentElement.querySelector("select");
  const open = month => {
    wanted = month;
    if (month === data.chosen) bring(); else setTriggerValue("month", month);
  };

  // Streamlit may still be moving things while it draws, so the days are held at the top for a moment, unless the reader scrolls.
  function bring(until = performance.now() + 3000) {
    const days = document.querySelector(".st-key-bc_month_days"), left = until - performance.now();
    if (!wanted || !days || left < 0) { wanted = null; return; }
    if (days.textContent.includes("Tháng " + wanted)) {
      if (left > 800) until = performance.now() + 800;
      days.style.scrollMarginTop = "12px";
      if (Math.abs(days.getBoundingClientRect().top - 12) > 4) days.scrollIntoView({ block: "start" });
    }
    clearTimeout(timer);
    timer = setTimeout(bring, 100, until);
  }

  const drawn = JSON.stringify(data);
  if (body.dataset.drawn !== drawn) { // drawn again only when it changed, to keep the focus
    body.dataset.drawn = drawn;
    body.replaceChildren(...data.months.map(({ month, note, used, error, outside }) => {
      const row = document.createElement("tr"), head = document.createElement("th"), button = document.createElement("button");
      if (month === data.chosen) row.setAttribute("aria-current", "true");
      button.type = "button";
      button.textContent = month;
      if (note) button.append(Object.assign(document.createElement("small"), { textContent: note }));
      head.scope = "row";
      head.append(button);
      row.append(head, ...[used, error, outside].map(value => Object.assign(document.createElement("td"), { textContent: value })));
      return row;
    }));
    list.replaceChildren(...data.months.map(({ month }) => new Option(month, month, false, month === data.chosen)));
  }
  [...body.rows].forEach((row, n) => { row.onclick = () => open(data.months[n].month); });
  list.onchange = () => open(list.value);
  if (wanted === data.chosen) bring();
}
