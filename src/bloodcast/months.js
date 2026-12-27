// The list of all months: a row tells Streamlit which month to open. Texts and numbers come from months.py.
let wanted = null; // the month just picked: its days come into view once they are drawn
let placed = null; // the month whose heading was given the focus: it is never taken back from a reader who went elsewhere
let timer = 0;
for (const own of ["wheel", "touchmove", "keydown", "pointerdown"]) document.addEventListener(own, () => { wanted = null; }, { passive: true, capture: true });

export default function ({ data, parentElement, setTriggerValue }) {
  const body = parentElement.querySelector("tbody");
  const open = month => {
    wanted = month;
    placed = null;
    if (month === data.chosen) bring(); else setTriggerValue("month", month);
  };

  // The days can take long on a busy server: wait for them. Streamlit may still be moving things while it draws, so once they are
  // there they are held at the top for a moment. A reader who scrolls ends both.
  function bring(until = performance.now() + 15000) {
    const days = document.querySelector(".st-key-bc_month_days"), left = until - performance.now();
    if (!wanted || !days || left < 0) { wanted = null; return; }
    if (days.textContent.includes("Tháng " + wanted)) {
      if (left > 2500) until = performance.now() + 2500;
      days.style.scrollMarginTop = "12px";
      if (Math.abs(days.getBoundingClientRect().top - 12) > 4) days.scrollIntoView({ block: "start" });
      const heading = days.querySelector(".bm .d"); // the keyboard and a screen reader go on from the days, not from the list
      if (heading && (placed !== wanted || document.activeElement === document.body)) { // body: drawn again, and the focus went with the old heading
        placed = wanted; heading.tabIndex = -1; heading.focus({ preventScroll: true }); }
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
  }
  [...body.rows].forEach((row, n) => { row.onclick = () => open(data.months[n].month); });
  if (wanted === data.chosen) bring();
}
