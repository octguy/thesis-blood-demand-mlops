// The navigation bar: which part is shown, its address, and what is said while a part is opening or away.
"use strict";

const CHECK_EVERY = 15000, GIVE_UP = 10000, SLOW = 12000;
const TRAINING = "workflowType=machine_learning";

// MLflow reads these before it draws anything: no assistant panel, no advert for the registry page or for
// "Detect Issues" (it is modal: hidden by a style only, it would still block the page) (the new page itself
// stays on, it is the one that shows aliases), light like the other parts.
const MLFLOW_SETTINGS = {
  "mlflow.assistant.fab.autoOpenedOnFirstLoad_v1": "true",
  "mlflow.assistant.panelOpen_v1": "false",
  "_mlflow_model_registry_promo_modal_dismissed_v1": "true",
  "_mlflow_dark_mode_toggle_enabled": "false",
  "mlflow.detectIssues.guidanceShown_v1": "true",
  "mlflow.workflowType_v1": '"machine_learning"',
};

const config = fetch("/bar/config.json").then((answer) => answer.json());

class Missing extends Error {}

async function ask(url) {
  // With this header Cloudflare Access answers 401 once the login has expired; without it, a redirect that a script cannot follow.
  const answer = await fetch(url, { signal: AbortSignal.timeout(GIVE_UP), cache: "no-store", headers: { "X-Requested-With": "XMLHttpRequest" } });
  if (answer.status === 401) {
    location.reload();  // the page itself is redirected to the login
    return new Promise(() => {});
  }
  if (!answer.ok) throw Object.assign(new Error(url), { status: answer.status });
  return answer;
}

async function named(url, what) {
  try {
    return await (await ask(url)).json();
  } catch (error) {
    if (error.status === 404) throw new Missing(what);
    throw error;
  }
}

async function modelPage() {
  const { model } = await config;
  if (!model) return `/models?${TRAINING}`;
  // A server holds one model. Its name can change with a release before this setting does, so it is asked for.
  const { registered_models: known = [] } = await named("/mlflow/ajax-api/2.0/mlflow/registered-models/search?max_results=10", "Chưa có mô hình nào được đăng ký.");
  if (!known.length) throw new Missing("Chưa có mô hình nào được đăng ký.");
  const name = encodeURIComponent((known.find((one) => one.name === model) || known[0]).name);
  return `/models/${name}?${TRAINING}`;
}

// Where MLflow keeps the table a reader left. Only written when there is none yet, so nobody loses what they chose.
function rememberColumns(experiment) {
  const place = `MLflowLocalStorage-1.1-ExperimentPage-${JSON.stringify([experiment])}-ReactComponentState`;
  const columns = ["tags.`outcome`", "tags.`decision_date`", "tags.`trigger`", "tags.`model_version`"];
  try {
    if (localStorage.getItem(place)) return;
    localStorage.setItem(place, JSON.stringify({ selectedColumns: columns, columnOrder: columns, columnWidths: { [columns[0]]: 230 }, runsHiddenMode: "SHOW_ALL" }));
  } catch { /* storage is off: MLflow's own columns */ }
}

async function decisionsPage() {
  const { decisions } = await config;
  if (!decisions) return `/experiments?${TRAINING}`;
  const byName = (name) => named(`/mlflow/ajax-api/2.0/mlflow/experiments/get-by-name?experiment_name=${encodeURIComponent(name)}`,
    "Chưa có quyết định nào được ghi lại.");
  // The name after a release that this setting does not know yet.
  const found = await byName(decisions).catch((error) => { if (error instanceof Missing && decisions !== "decisions") return byName("decisions"); throw error; });
  // The columns that matter are saved with the experiment as a shared view. A store without one gets the few that every
  // decision has: MLflow's own columns are mostly empty here and leave no room for the name, which ends with the outcome.
  // Not on a phone: there MLflow puts the names of the runs behind all columns of the view.
  const prefix = "mlflow.sharedViewState.";
  const view = innerWidth >= 600 && (found.experiment.tags || []).find((tag) => tag.key.startsWith(prefix));
  if (!view && innerWidth >= 600) rememberColumns(found.experiment.experiment_id);
  return `/experiments/${found.experiment.experiment_id}/runs?${TRAINING}${view ? `&viewStateShareKey=${encodeURIComponent(view.key.slice(prefix.length))}` : ""}`;
}

// `start` gives the address inside the part. MLflow pages live after a "#", which the bar's own address repeats.
const PARTS = {
  "/": { name: "Dự báo", cover: true, health: "/forecast/_stcore/health", start: () => "/forecast/?embed=true&embed_options=light_theme" },
  "/van-hanh": {
    name: "Vận hành", health: "/grafana/api/health",
    start: async () => {
      const asked = new URLSearchParams(location.search);
      for (const key of [...asked.keys()]) if (key.startsWith("var-")) asked.delete(key);
      asked.set("orgId", "1"); asked.set("theme", "light"); asked.set("kiosk", "1");
      return `/grafana/d/${(await config).dashboard}/operations?${asked}`;
    },
  },
  "/mo-hinh": { name: "Các phiên bản", tab: "Mô hình", health: "/mlflow/health", mlflow: "/mlflow/", start: modelPage },
  "/mo-hinh/quyet-dinh": { name: "Lịch sử quyết định", tab: "Mô hình", health: "/mlflow/health", mlflow: "/mlflow/", start: decisionsPage },
  "/thu-nghiem": { name: "Thử nghiệm", health: "/mlflow-dev/health", mlflow: "/mlflow-dev/", start: () => `/experiments?${TRAINING}` },
};

const main = document.querySelector("main");
const bar = document.querySelector(".bar"), sub = document.querySelector(".sub");
const tabOf = (path) => (path.startsWith("/mo-hinh") ? "/mo-hinh" : path);
let shown = null, lastModelPath = "/mo-hinh";

function say(part, text, { over = false, retry = false } = {}) {
  part.message.hidden = !text;
  part.message.classList.toggle("over", over);
  part.message.replaceChildren(text || "");
  if (!retry) return;
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Thử lại";
  button.onclick = () => load(part);
  part.message.append(button);
}

function settle(part) {
  part.state = "open";
  clearTimeout(part.slow);
  part.frame.className = "";
  say(part, "");
}

async function load(part) {
  if (part.state === "opening") return;
  part.state = "opening";
  clearTimeout(part.slow);
  say(part, `Đang mở ${part.name.toLowerCase()}…`);
  part.slow = setTimeout(() => say(part, "Phần này đang mở chậm hơn thường lệ. Có thể xem phần khác trong lúc chờ."), SLOW);
  try {
    await ask(part.health);
    let start = await part.start();
    if (part.mlflow) {
      part.home = start;
      start = `${part.mlflow}#${part.wanted || start}`;
      part.wanted = null;
      try { for (const [key, value] of Object.entries(MLFLOW_SETTINGS)) localStorage.setItem(key, value); } catch { /* storage is off */ }
    }
    part.frame?.remove();
    part.frame = document.createElement("iframe");
    part.frame.title = part.name;
    part.frame.className = "opening";
    part.frame.src = start;
    part.frame.onload = () => settle(part);
    part.section.append(part.frame);
  } catch (error) {
    part.state = "away";
    clearTimeout(part.slow);
    say(part, error instanceof Missing ? error.message : "Phần này chưa mở được. Các phần khác vẫn dùng được.", { retry: true });
  }
}

// Every MLflow page is opened in "Model training" mode, also when a link does not ask for it.
const training = (address) => (address.includes("workflowType=") ? address : `${address}${address.includes("?") ? "&" : "?"}${TRAINING}`);
const insideOf = (part) => part.frame.contentWindow.location.hash.slice(1);
const pageOf = (address) => address.split("?")[0].replace(/\/$/, "");

function markModelPage(address) {
  const decisions = PARTS["/mo-hinh/quyet-dinh"].home;
  const page = pageOf(address);
  const current = /^\/models(?:\/|$)/.test(page) ? "/mo-hinh"
    : decisions && page.startsWith("/experiments/") && page.split("/")[2] === decisions.split("/")[2] ? "/mo-hinh/quyet-dinh" : null;
  for (const link of sub.querySelectorAll("a")) mark(link, link.pathname === current);
  const name = current ? PARTS[current].name : "Mô hình";
  const title = current ? `Mô hình: ${name.toLowerCase()} · Bloodcast` : "Mô hình · Bloodcast";
  if (document.title !== title) document.title = title;
  if (shown.frame.title !== name) {
    shown.frame.title = name;
    shown.section.setAttribute("aria-label", name);
  }
}

function show() {
  let path = location.pathname;
  // The second frame hosts all experiments. Only the decisions experiment gets a highlight.
  if (path === "/mo-hinh" && /^#\/(?!models)/.test(location.hash)) {
    path = "/mo-hinh/quyet-dinh";
    history.replaceState(null, "", path + location.hash);
  }
  const part = PARTS[path];
  if (!part) return;
  shown = part;
  if (tabOf(path) === "/mo-hinh") lastModelPath = path;
  document.title = `${part.tab ? `${part.tab}: ${part.name.toLowerCase()}` : part.name} · Bloodcast`;
  sub.hidden = tabOf(path) !== "/mo-hinh";
  for (const link of bar.querySelectorAll("a")) mark(link, link.pathname === tabOf(path));
  for (const link of sub.querySelectorAll("a")) mark(link, !location.hash && link.pathname === path);
  if (!part.section) {
    part.section = document.createElement("section");
    part.section.className = "part";
    part.section.setAttribute("aria-label", part.name);
    part.message = document.createElement("p");
    part.message.className = "message";
    part.message.setAttribute("role", "status");
    part.section.append(part.message);
    main.append(part.section);
    if (part.mlflow && location.hash.startsWith("#/")) part.wanted = training(location.hash.slice(1));
    load(part);
  } else if (part.state === "away") load(part);
  for (const other of Object.values(PARTS)) other.section?.classList.toggle("shown", other === part);
}

function mark(link, current) {
  if (link.hasAttribute("aria-current") === current) return;
  if (current) {
    link.setAttribute("aria-current", "page");
    link.scrollIntoView({ block: "nearest", inline: "nearest" });  // four tabs are wider than a phone
  } else link.removeAttribute("aria-current");
}

document.querySelector("header").addEventListener("click", (event) => {
  const link = event.target.closest("a");
  if (!link || link.origin !== location.origin || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  const inBar = bar.contains(link), here = inBar ? tabOf(location.pathname) === link.pathname : location.pathname === link.pathname;
  if (here && shown.mlflow && shown.state === "open") {  // pressing the open tab goes back to its first page
    if (pageOf(insideOf(shown)) !== pageOf(shown.home)) shown.frame.contentWindow.location.hash = shown.home;
    return;
  }
  if (here) return;
  history.pushState(null, "", inBar && link.pathname === "/mo-hinh" ? lastModelPath : link.pathname);
  show();
  // A name below "Mô hình" means its own first page, not the run that was opened from there earlier.
  if (!inBar && shown.mlflow && shown.state === "open" && pageOf(insideOf(shown)) !== pageOf(shown.home)) shown.frame.contentWindow.location.hash = shown.home;
});
addEventListener("popstate", show);
addEventListener("hashchange", () => {  // an address typed by hand
  if (shown?.mlflow && shown.state === "open" && location.hash.startsWith("#/") && location.hash.slice(1) !== insideOf(shown)) {
    shown.frame.contentWindow.location.hash = training(location.hash.slice(1));
  }
});

// The address follows the page opened inside MLflow, so that it can be copied, reloaded and bookmarked.
setInterval(() => {
  if (!shown?.mlflow || shown.state !== "open") return;
  const inside = insideOf(shown);
  const hash = !inside || pageOf(inside) === pageOf(shown.home) ? "" : `#${inside}`;
  if (location.hash !== hash) history.replaceState(null, "", location.pathname + hash);
  if (shown.tab && inside) markModelPage(inside);
}, 500);

// A part that stops answering while it is open, or that was away, is watched only while it is on the screen.
setInterval(async () => {
  const part = shown;
  if (!part || document.hidden || part.state === "opening") return;
  if (part.state === "away") return load(part);
  try {
    await ask(part.health);
    if (part.missed > 1) {
      say(part, "");
      part.frame.className = "";
    }
    part.missed = 0;
  } catch {
    part.missed = (part.missed || 0) + 1;
    if (part.missed !== 2) return;
    // The forecast page covers itself with an error of its own, so there the message takes its place.
    if (part.cover) part.frame.className = "opening";
    say(part, part.cover ? "Mất kết nối với phần này. Đang thử lại." : "Mất kết nối với phần này. Những gì đang hiện có thể đã cũ. Đang thử lại.",
      { over: !part.cover });
  }
}, CHECK_EVERY);

// The runs that can be chosen, each at an address of its own; the part that is open stays open in the other run.
const runs = document.querySelector(".runs");
config.then(({ runs: known, credit }) => {
  document.querySelector(".credit").hidden = credit === "none";
  for (const { name, url } of known) runs.add(new Option(name, url, false, new URL(url).origin === location.origin));
  if (!known.some(({ url }) => new URL(url).origin === location.origin)) runs.selectedIndex = -1;  // opened at another address
  runs.hidden = known.length < 2;
});
runs.addEventListener("change", () => { location.href = new URL(location.pathname, runs.value).href; });
addEventListener("pageshow", (event) => {  // back from another run: the list says again which one this is
  if (event.persisted) runs.value = [...runs.options].find((option) => new URL(option.value).origin === location.origin)?.value;
});
config.then(({ workbench }) => {
  const link = bar.querySelector('a[href="/thu-nghiem"]');
  link.hidden = !workbench;
  // A direct visit marked this tab while it was still hidden and could not scroll.
  if (workbench && link.hasAttribute("aria-current")) link.scrollIntoView({ block: "nearest", inline: "nearest" });
});
show();
