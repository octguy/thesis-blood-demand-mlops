import { join } from 'node:path';
import { expect, test } from '@playwright/test';

const bar = join(__dirname, '../../docker/navbar/shell/bar');

// Minimal MLflow 3.18 markup. Serve both injected files exactly as the proxy does.
test.beforeEach(async ({ page }) => {
  await page.route('**/bar/mlflow.*', route =>
    route.fulfill({ path: join(bar, new URL(route.request().url()).pathname.split('/').pop()!) }));
  await page.route('**/mlflow/', route => route.fulfill({
    contentType: 'text/html',
    body: '<link rel="stylesheet" href="/bar/mlflow.css"><script src="/bar/mlflow.js"></script><main></main>',
  }));
});

test('a trace-only experiment opens all time, internal links keep filters and explicit time ranges', async ({ page }) => {
  await page.route('**/ajax-api/**', route => {
    const body = route.request().postDataJSON();
    const traces = body.locations?.[0].mlflow_experiment.experiment_id === '9';
    return route.fulfill({ json: traces ? { traces: [{}] } : {} });
  });
  await page.goto('/mlflow/#/experiments/9/runs');
  await expect(page).toHaveURL('/mlflow/#/experiments/9/traces?startTimeLabel=ALL');
  await page.evaluate(() => {
    history.pushState(null, '', '#/experiments/8/traces?filter=test');
    document.querySelector('main')!.textContent = 'Traces';
  });
  await expect(page).toHaveURL('/mlflow/#/experiments/8/traces?filter=test&startTimeLabel=ALL');
  await page.goto('/mlflow/#/experiments/8/traces?startTimeLabel=LAST_7_DAYS');
  await page.reload();
  await expect(page).toHaveURL('/mlflow/#/experiments/8/traces?startTimeLabel=LAST_7_DAYS');
});

test('the outcome replaces Ready and previously empty columns return when a row gains data', async ({ page }) => {
  await page.goto('/mlflow/#/models/demand');
  await page.locator('main').evaluate(main => main.innerHTML = `
    <div role="table">
      <div role="row"><div role="columnheader"></div><div role="columnheader">Version</div>
        <div role="columnheader">Created by</div><div role="columnheader">Tags</div></div>
      <div role="row"><div role="cell"><span><span role="img"></span></span></div>
        <div role="cell" class="model-version">Version 4</div><div role="cell">-</div>
        <div role="cell"><div role="status" title="outcome"><span title="outcome">outcome</span><span title="rejected">: rejected</span></div></div></div>
    </div>`);
  await expect(page.getByRole('cell', { name: 'rejected', exact: true })).toBeVisible();
  await expect(page.getByRole('img')).toHaveCount(0);
  const creator = page.getByRole('columnheader', { name: 'Created by' });
  await expect(creator).toBeHidden();
  await page.getByText('-', { exact: true }).evaluate(node => node.innerHTML = '<a href="#/runs/4" aria-label="Run"></a>');
  await expect(creator).toBeVisible();
  await expect(page.getByRole('link', { name: 'Run' })).toHaveCount(1);
});

test('only confirmed empty tabs disappear, populated and unavailable tabs stay accessible', async ({ page }) => {
  await page.route('**/ajax-api/**', route => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith('/runs/get')) return route.fulfill({ json: { run: { data: { metrics: [{ key: 'system/cpu' }] } } } });
    if (path.endsWith('/logged-models/search')) return route.fulfill({ status: 503 });
    if (path.endsWith('/traces/search')) return route.fulfill({ json: {} });
    return route.fulfill({ json: { runs: [{}] } });
  });
  await page.goto('/mlflow/#/experiments/8/runs/abc');
  await page.locator('main').evaluate(main => main.innerHTML = `
    <aside><nav><a href="#/experiments/8/models">Models</a><a href="#/experiments/8/traces">Traces</a></nav></aside>
    <button role="tab" id="run-trigger-evaluations">Traces</button>
    <button role="tab" id="run-trigger-system-metrics">System metrics</button>`);
  await expect(page.getByRole('tab', { name: 'Traces' })).toHaveCount(0);
  await expect(page.getByRole('tab', { name: 'System metrics' })).toBeVisible();
  if (page.viewportSize()!.width > 600) {
    await expect(page.getByRole('link', { name: 'Traces' })).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'Models' })).toBeVisible();
    await page.goto('/mlflow/#/models');
    await expect(page.getByRole('tab', { name: 'Traces' })).toBeVisible();
    await expect(page.getByRole('link', { name: 'Traces' })).toHaveCount(0);
  }
});
