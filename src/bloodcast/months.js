// The list of all months: a row or the list tells Streamlit which month to open. Texts and numbers come from months.py.
let wanted = null; // the month just picked: its days come into view once they are drawn

export default function ({ data, parentElement, setTriggerValue }) {
  const body = parentElement.querySelector("tbody"), list = parentElement.querySelector("select");
  const open = month => {
    wanted = month;
    if (month === data.chosen) bring(); else setTriggerValue("month", month);
  };

  function bring(tries = 30) {
    const days = document.querySelector(".st-key-bc_month_days");
    if (!days?.textContent.includes("Tháng " + wanted)) { if (tries) setTimeout(bring, 100, tries - 1); return; }
    wanted = null;
    days.style.scrollMarginTop = "12px";
    days.scrollIntoView({ block: "start" });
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
