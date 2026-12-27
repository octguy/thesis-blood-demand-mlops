// The guided tour of the forecast page: the button, the first-visit offer and the panel. Texts come from tour.py.
// Streamlit calls the default export again after a rerun, and loads this module once for each page load, so what must
// survive a rerun is kept here. Nothing on the page is changed: the ring is drawn over it, wherever it is now.
const SEEN = "bloodcast-tour-seen";
let step = -1; // -1: closed
let seen = false;
let ending = 0;

function visited() {
  try { return seen || localStorage.getItem(SEEN) === "1"; } catch { return seen; }
}

function remember() {
  seen = true;
  try { localStorage.setItem(SEEN, "1"); } catch { /* no storage: remembered until the page is loaded again */ }
}

// A section that is opened comes to the top of the screen, once its content is there; the reader's own scrolling ends that.
let opened = null;
function lift() {
  if (!opened?.section.isConnected || !opened.section.open || performance.now() > opened.until) return;
  if (Math.abs(opened.section.getBoundingClientRect().top - 12) > 4) opened.section.scrollIntoView({ block: "start" });
  setTimeout(lift, 100);
}
document.addEventListener("click", event => {
  const section = event.target.closest?.("summary")?.parentElement;
  if (!section) return;
  opened = { section, until: performance.now() + 2500 };
  section.style.scrollMarginTop = "12px";
  setTimeout(lift, 100);
});
for (const own of ["wheel", "touchmove", "keydown", "pointerdown"]) document.addEventListener(own, () => { opened = null; }, { passive: true, capture: true });

export default function ({ data, parentElement }) {
  const find = name => parentElement.querySelector("." + name);
  const [start, offer, skip, layer, ring, panel] = ["start", "offer", "skip", "layer", "ring", "panel"].map(find);
  const [count, text, back, next, close] = ["count", "text", "back", "next", "close"].map(find);
  const steps = data.steps;
  let frame = 0;
  clearTimeout(ending);

  // One box around everything this place names, or null while Streamlit is drawing it again.
  function box() {
    const found = steps[step].places.map(where => document.querySelector(where)).filter(Boolean)
      .map(element => element.getBoundingClientRect()).filter(area => area.width && area.height);
    if (!found.length) return null;
    return {
      left: Math.min(...found.map(a => a.left)) - 6, top: Math.min(...found.map(a => a.top)) - 6,
      right: Math.max(...found.map(a => a.right)) + 6, bottom: Math.max(...found.map(a => a.bottom)) + 6,
    };
  }

  function follow() {
    cancelAnimationFrame(frame);
    if (step < 0) return;
    const at = box();
    ring.hidden = !at;
    if (at) {
      const left = Math.max(at.left, 3), right = Math.min(at.right, innerWidth - 3);
      Object.assign(ring.style, { left: left + "px", top: at.top + "px", width: right - left + "px", height: at.bottom - at.top + "px" });
      // The panel stays at the bottom, and moves to the top only when it would cover the place it talks about.
      const room = panel.offsetHeight + 20;
      if (at.bottom <= innerHeight - room) panel.classList.remove("top");
      else if (at.top >= room) panel.classList.add("top");
    }
    frame = requestAnimationFrame(follow);
  }

  function bring() {
    const place = steps[step].places.map(where => document.querySelector(where)).filter(Boolean).pop();
    place?.scrollIntoView({ block: "center" });
  }

  function draw() {
    offer.hidden = visited();
    start.setAttribute("aria-expanded", String(step >= 0));
    if (step < 0) return;
    count.textContent = `${step + 1}/${steps.length}`;
    if (text.textContent !== steps[step].text) text.textContent = steps[step].text;
    back.hidden = step === 0;
    next.textContent = step === steps.length - 1 ? "Xong" : "Tiếp";
  }

  function show() {
    layer.hidden = false;
    // The top layer keeps the panel above everything Streamlit draws; an old browser gets the z-index instead.
    if (layer.showPopover && !layer.matches(":popover-open")) layer.showPopover();
  }

  function go(to) {
    step = to;
    draw();
    show();
    bring();
    follow();
    next.focus({ preventScroll: true });
  }

  function finish() {
    step = -1;
    cancelAnimationFrame(frame);
    if (layer.hidePopover && layer.matches(":popover-open")) layer.hidePopover();
    layer.hidden = true;
    draw();
    start.focus();
  }

  start.onclick = () => { remember(); go(0); };
  skip.onclick = () => { remember(); draw(); start.focus(); };
  back.onclick = () => go(step - 1);
  next.onclick = () => (step === steps.length - 1 ? finish() : go(step + 1));
  close.onclick = finish;
  // Tab goes round inside the panel; Escape closes the tour from anywhere on the page.
  panel.onkeydown = event => {
    if (event.key !== "Tab") return;
    const stops = [...panel.querySelectorAll("button")].filter(button => !button.hidden);
    const now = stops.indexOf(parentElement.activeElement);
    event.preventDefault();
    stops[(now + (event.shiftKey ? -1 : 1) + stops.length) % stops.length].focus();
  };
  const escape = event => {
    if (event.key === "Escape" && step >= 0) { event.preventDefault(); finish(); }
  };
  document.addEventListener("keydown", escape);

  draw();
  if (step >= 0) {
    const fresh = layer.hidden; // Streamlit made the component anew: open where the reader was
    show();
    follow();
    const at = box();
    if (at && (at.top < 0 || at.bottom > innerHeight)) bring();
    if (fresh) next.focus({ preventScroll: true });
  }

  return () => {
    cancelAnimationFrame(frame);
    document.removeEventListener("keydown", escape);
    // Gone for good, not just drawn again: do not open by itself much later.
    ending = setTimeout(() => { step = -1; }, 2000);
  };
}
