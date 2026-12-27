// MLflow 3.18 under the read-only bar. Leave unfamiliar controls and failed lookups visible.
"use strict";

(() => {
  if (!/^\/mlflow(-dev)?\/$/.test(location.pathname)) return;
  const all = (selector, root = document) => root.querySelectorAll(selector);
  const hide = (node, hidden) => node.toggleAttribute("data-bc-hidden", hidden);
  const path = () => location.hash.slice(1).split("?")[0].replace(/\/$/, "");

  // MLflow uses hash routes and pushState for its own tabs. Keep explicit ranges and trace links.
  function defaultRange() {
    if (!/\/(traces|runs\/[^/]+\/evaluations)$/.test(path())) return;
    const query = new URLSearchParams(location.hash.split("?")[1]);
    if (!query.has("startTimeLabel")) {
      location.replace(location.hash + (location.hash.includes("?") ? "&" : "?") + "startTimeLabel=ALL");
    }
  }
  defaultRange();

  // Ask for one record without a date filter. The current page of a filtered list can be empty.
  async function hasRecords(kind, experiment, filter) {
    const traces = kind === "traces";
    const scope = traces ? { locations: [{ mlflow_experiment: { experiment_id: experiment } }] } : { experiment_ids: [experiment] };
    const response = await fetch(`ajax-api/${traces ? "3.0" : "2.0"}/mlflow/${kind}/search`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...scope, filter, max_results: 1 }),
    });
    if (!response.ok) return;
    const data = await response.json();
    return !!data[kind === "logged-models" ? "models" : kind]?.length;
  }

  async function hasSystemMetrics(run) {
    const response = await fetch("ajax-api/2.0/mlflow/runs/get?run_id=" + run);
    if (!response.ok) return;
    const { run: { data } } = await response.json();
    return (data.metrics || []).some(metric => metric.key.startsWith("system/"));
  }

  // A late answer belongs to the old page. Changing pages replaces the state object.
  async function check(state, key, request) {
    try {
      state[key] = await request;
      schedule();
    } catch { /* Offline or unknown response: leave the tab available. */ }
  }

  let experiment = {}, details = {};
  function navigation() {
    const [, pageId, tab, item] = path().match(/^\/experiments\/(\d+)(?:\/(runs|models|traces)(?:\/([\w-]+))?)?(?:\/|$)/) || [];
    // Home and the registry keep the previous experiment's sidebar.
    const id = pageId || document.querySelector('aside nav a[href^="#/experiments/"]')?.hash.match(/^#\/experiments\/(\d+)\//)?.[1];
    if (experiment.id !== id) {
      experiment = { id };
      if (id) {
        check(experiment, "runs", hasRecords("runs", id));
        check(experiment, "models", hasRecords("logged-models", id));
        check(experiment, "traces", hasRecords("traces", id));
      }
    }
    const key = item && tab !== "traces" ? `${id}/${tab}/${item}` : null;
    if (details.key !== key) {
      details = { key };
      if (key) {
        const field = tab === "runs" ? "mlflow.sourceRun" : "mlflow.modelId";
        check(details, "traces", hasRecords("traces", id, "metadata.`" + field + "` = '" + item + "'"));
        if (tab === "runs") check(details, "system", hasSystemMetrics(item));
      }
    }
    for (const link of all('aside nav a[href^="#/"]')) {
      const [, target, section] = link.hash.match(/^#\/experiments\/(\d+)\/(runs|models|traces)(?:\?|$)/) || [];
      hide(link.closest("li") || link, id === target && experiment[section] === false);
    }
    for (const node of all('[role="tab"][id$="-trigger-evaluations"], main nav a[href*="/models/"][href$="/traces"]'))
      hide(node, details.traces === false);
    for (const node of all('[role="tab"][id$="-trigger-system-metrics"]')) hide(node, details.system === false);

    if (id && /^\/experiments\/\d+(?:\/runs)?$/.test(path()) && experiment.runs === false && experiment.traces) {
      const query = new URLSearchParams(location.hash.split("?")[1]);
      if (!query.has("startTimeLabel")) query.set("startTimeLabel", "ALL");
      location.replace(`#/experiments/${id}/traces?${query}`);
    }
  }

  function emptyColumn(header, cells) {
    // MLflow uses "-" for missing values. Icon-only links and controls also count as data.
    const empty = cells.length > 0 && cells.every(cell => cell && /^(?:-|—)?$/.test(cell.textContent.trim())
      && !cell.querySelector('a,button,input,img,svg,[role="button"],[role="img"]'));
    hide(header, empty);
    for (const cell of cells) if (cell) hide(cell, empty);
  }

  function tables() {
    for (const header of all('[role="columnheader"][col-id="attributes.`Source`"], [role="columnheader"][col-id="attributes.`Models`"]')) {
      const grid = header.closest('[role="grid"],[role="treegrid"]');
      if (grid) emptyColumn(header, [...all(`[role="gridcell"][col-id="${header.getAttribute("col-id")}"]`, grid)]);
    }
    for (const table of all('[role="table"]')) {
      const headers = [...all('[role="columnheader"]', table)];
      for (const [i, header] of headers.entries()) {
        if (!["Created by", "Source", "Models", "Tokens", "Actions", "Stage (deprecated)"].includes(header.textContent.trim())) continue;
        const rows = all('[role="row"]:has(> [role="cell"])', table);
        emptyColumn(header, [...rows].map(row => row.children[i]));
      }
      // The small unlabeled cell beside the version is the registry's "Ready" icon.
      for (const version of all(".model-version", table)) {
        const row = version.parentElement, icon = version.previousElementSibling;
        const header = headers[[...row.children].indexOf(icon)];
        if (!header || header.textContent.trim() || icon.textContent.trim() || !icon.querySelector('[role="img"]') || icon.querySelector("a,button")) continue;
        const tag = name => row.querySelector(`[role="status"][title="${name}"] span[title] + span[title]`)?.title;
        const status = tag("outcome") || tag("status");
        const outcome = status === "in use" ? "in service" : status === "shadow" ? "on trial" : status;
        if (["in service", "on trial", "replaced", "rejected"].includes(outcome)) {
          icon.dataset.bcOutcome = outcome;
          header.dataset.bcOutcome = "Outcome";
        } else delete icon.dataset.bcOutcome;
      }
    }
    for (const item of all('[data-testid="descriptions-item"]')) {
      if (item.querySelector('[data-testid="descriptions-item-label"]')?.textContent === "Stage (deprecated)")
        hide(item, item.querySelector('[data-testid="descriptions-item-content"]')?.textContent.trim() === "None");
    }
    for (const table of all('[data-testid="editable-table"]')) {
      const header = table.querySelector("th:last-child");
      if (header?.textContent === "Actions") {
        const cells = [...all("tr[data-row-key] td:last-child", table)];
        const empty = cells.every(cell => !cell.textContent.trim()
          && !cell.querySelector('a,input,img,button:not([data-testid="editable-table-button-edit"],[data-testid="editable-table-button-delete"])'));
        for (const node of [header, ...cells, ...all("col:last-child", table)]) hide(node, empty);
      }
    }
    for (const header of all('[data-testid="experiment-view-compare-runs-section-header"]'))
      hide(header, /^System metrics\s*\(0\)/.test(header.textContent));
  }

  // React replaces rows when sorting, paging and scrolling. Batch the changes before paint.
  let pending = false;
  function schedule() {
    if (pending) return;
    pending = true;
    requestAnimationFrame(() => {
      pending = false;
      defaultRange();
      navigation();
      tables();
    });
  }
  new MutationObserver(schedule).observe(document, { childList: true, subtree: true, characterData: true, attributeFilter: ["href", "title", "col-id"] });
  addEventListener("hashchange", schedule);
})();
