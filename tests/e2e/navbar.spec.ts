import { join } from 'node:path';
import { expect, test as base, type Page } from '@playwright/test';

const root = join(__dirname, '../../docker/navbar/shell');
const routes = ['/', '/van-hanh', '/mo-hinh', '/mo-hinh/quyet-dinh', '/thu-nghiem'];
const forecast = '/forecast/?embed=true&embed_options=light_theme';
const operations = '/grafana/d/bloodcast-operations/operations';
const dashboard = operations + '?orgId=1&theme=light&kiosk=1';
const training = 'workflowType=machine_learning';
const model = 'platelet-demand';
const decisions = 'decisions';
const registry = '/mlflow/ajax-api/2.0/mlflow/registered-models/search?max_results=10';
const experiment = '/mlflow/ajax-api/2.0/mlflow/experiments/get-by-name?experiment_name=' + decisions;
const modelHome = `/mlflow/#/models/${model}?${training}`;
const run = '/experiments/42/runs/abc123?tab=metrics';
const otherOrigin = 'https://second-run.example';
const forecastHealth = '/forecast/_stcore/health';
const grafanaHealth = '/grafana/api/health';

function configuration(origin: string) {
  return {
    dashboard: 'bloodcast-operations', model, decisions, workbench: 'mlflow-dev:5000', credit: '', noView: false,
    runs: [{ name: 'Tiểu cầu', url: origin }, { name: 'Hồng cầu', url: otherOrigin }],
  };
}

type Backend = { config: ReturnType<typeof configuration>, requests: string[] };

const test = base.extend<{ backend: Backend }>({
  backend: [async ({ page, baseURL }, use) => {
    const origin = new URL(baseURL!).origin;
    const config = configuration(origin);
    const requests: string[] = [];
    const errors: string[] = [];
    page.on('pageerror', error => errors.push(error.message));

    // Only the backends are fake. Never fall through to a server, including on a run switch.
    await page.route('**/*', route => {
      const request = route.request();
      const url = new URL(request.url());
      const path = url.pathname;
      const address = path + url.search;
      requests.push(address);
      if (request.method() === 'GET' && [origin, otherOrigin].includes(url.origin)) {
        if (routes.includes(path) && (path !== '/thu-nghiem' || config.workbench))
          return route.fulfill({ path: join(root, 'index.html') });
        if (['/bar/bar.js', '/bar/bar.css', '/bar/icon.svg', '/bar/mlflow.css'].includes(path))
          return route.fulfill({ path: join(root, path) });
        if (path === '/bar/config.json') return route.fulfill({ json: config });
        if ([forecastHealth, '/mlflow/health', '/mlflow-dev/health'].includes(address))
          return route.fulfill({ body: 'ok' });
        if (address === grafanaHealth) return route.fulfill({ json: { database: 'ok' } });
        if (address === registry) return route.fulfill({ json: { registered_models: [{ name: model }] } });
        if (address === experiment) return route.fulfill({ json: { experiment: {
          name: decisions, experiment_id: '42', tags: [
            { key: 'owner', value: 'ops' }, ...(config.noView ? [] : [{ key: 'mlflow.sharedViewState.audit+view', value: '{}' }]),
          ],
        } } });
        if ([forecast, '/mlflow/', '/mlflow-dev/'].includes(address) || path === operations) {
          const css = path.startsWith('/mlflow') ? '<link rel="stylesheet" href="/bar/mlflow.css">' : '';
          return route.fulfill({
            contentType: 'text/html',
            body: `<!doctype html>${css}<input aria-label="Filter"><a href="#${run}">Run details</a>`,
          });
        }
      }
      errors.push(`Unexpected request: ${request.method()} ${request.url()}`);
      return route.abort();
    });
    await use({ config, requests });
    expect(errors).toEqual([]);
  }, { auto: true }],
});

const bar = (page: Page) => page.getByRole('navigation', { name: 'Các phần của Bloodcast' });
const sub = (page: Page) => page.getByRole('navigation', { name: 'Mô hình', exact: true });
const link = (page: Page, name: string) => page.getByRole('link', { name, exact: true });
const selector = (page: Page) => page.getByRole('combobox', { name: 'Chọn lần chạy' });
const frame = (page: Page, name: string) => page.getByTitle(name, { exact: true });

async function expectPart(page: Page, name: string, address: string) {
  const isModel = ['Các phiên bản', 'Lịch sử quyết định', 'Mô hình'].includes(name);
  const hasSubpage = isModel && name !== 'Mô hình';
  await expect(page).toHaveTitle(`${hasSubpage ? 'Mô hình: ' + name.toLowerCase() : name} · Bloodcast`);
  await expect(bar(page).locator('[aria-current="page"]')).toHaveText(isModel ? 'Mô hình' : name);
  await expect(sub(page)).toBeVisible({ visible: isModel });
  if (hasSubpage) await expect(sub(page).locator('[aria-current="page"]')).toHaveText(name);
  else if (isModel) await expect(sub(page).locator('[aria-current]')).toHaveCount(0);
  await expect(page.getByRole('region')).toHaveAccessibleName(name);
  await expect(frame(page, name)).toBeVisible();
  await expect(page.locator('iframe:visible')).toHaveCount(1);
  await expect(page.getByRole('status')).toBeHidden();
  await expect.poll(() => frame(page, name).evaluate((element: HTMLIFrameElement) => {
    const { pathname, search, hash } = element.contentWindow!.location;
    return pathname + search + hash;
  })).toBe(address);
}

function decisionsHome(page: Page) {
  const view = page.viewportSize()!.width >= 600 ? '&viewStateShareKey=audit%2Bview' : '';
  return `/mlflow/#/experiments/42/runs?${training}${view}`;
}

for (const [path, name, address, health] of [
  ['/', 'Dự báo', forecast, forecastHealth],
  ['/van-hanh?from=now-7d&orgId=9&theme=dark&kiosk=0&var-shadow=stale&var-shadow_none=old', 'Vận hành',
    operations + '?from=now-7d&orgId=1&theme=light&kiosk=1', grafanaHealth],
  ['/mo-hinh', 'Các phiên bản', modelHome, '/mlflow/health'],
  ['/mo-hinh/quyet-dinh', 'Lịch sử quyết định', '', '/mlflow/health'],
  ['/thu-nghiem', 'Thử nghiệm', `/mlflow-dev/#/experiments?${training}`, '/mlflow-dev/health'],
]) {
  test(`direct route ${path} opens only ${name}`, async ({ page, backend }) => {
    await page.goto(path);
    await expect(page).toHaveURL(path);
    await expectPart(page, name, address || decisionsHome(page));
    await expect(page.locator('iframe')).toHaveCount(1);
    expect(backend.requests.filter(url => url.endsWith('/health'))).toEqual([health]);
    expect(backend.requests.filter(url => url.includes('/ajax-api/'))).toEqual(
      path === '/mo-hinh' ? [registry] : path === '/mo-hinh/quyet-dinh' ? [experiment] : [],
    );
    await expect(link(page, name)).toBeInViewport({ ratio: 1 });
    await expect(link(page, 'CC BY 4.0')).toHaveAttribute('target', '_blank');
    await expect(selector(page)).toHaveValue(new URL(page.url()).origin);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  });
}

for (const [width, workbench] of [[360, ''], [390, ''], [390, 'mlflow-dev:5000']] as const) test(`the run can be chosen at ${width} px ${workbench ? 'beside four tabs' : ''}`, async ({ page, backend }) => {
  backend.config.workbench = workbench;
  await page.setViewportSize({ width, height: 800 });
  await page.goto('/');
  await expectPart(page, 'Dự báo', forecast);
  const inSight = async (what: ReturnType<typeof link>) => {
    const box = (await what.boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(width);
    return box;
  };
  await expect(selector(page)).toBeVisible();
  await inSight(selector(page));
  for (const name of ['Liang và cộng sự, Zenodo', 'CC BY 4.0'])
    await expect(link(page, name)).toBeInViewport({ ratio: 1 });
  if (!workbench) for (const name of ['Dự báo', 'Vận hành', 'Mô hình']) {
    const tab = await inSight(link(page, name));
    expect(tab.x + tab.width).toBeLessThanOrEqual((await selector(page).boundingBox())!.x); // nothing lies under the selector
  } else { // the fourth tab is brought into view beside the selector, not under it
    await page.goto('/thu-nghiem');
    await expect(link(page, 'Thử nghiệm')).toHaveAttribute('aria-current', 'page');
    await expect(async () => expect((await inSight(link(page, 'Thử nghiệm'))).x + (await link(page, 'Thử nghiệm').boundingBox())!.width)
      .toBeLessThanOrEqual((await inSight(selector(page))).x)).toPass({ timeout: 3000 });
  }
});

test('disabled workbench, private data and a single run hide their controls', async ({ page, backend }) => {
  backend.config.workbench = '';
  backend.config.credit = 'none';
  backend.config.runs.length = 1;
  await page.goto('/mo-hinh');
  await expectPart(page, 'Các phiên bản', modelHome);
  await expect(bar(page).getByRole('link')).toHaveText(['Dự báo', 'Vận hành', 'Mô hình']);
  await expect(selector(page)).toBeHidden();
});

test('keyboard focus follows the tab order and Enter activates both navigation levels', async ({ page }) => {
  await page.goto('/');
  await expectPart(page, 'Dự báo', forecast);
  for (const name of ['Dự báo', 'Vận hành', 'Mô hình']) {
    await page.keyboard.press('Tab');
    await expect(link(page, name)).toBeFocused();
    await expect(link(page, name)).toHaveCSS('outline-style', 'solid');
  }
  await page.keyboard.press('Enter');
  await expectPart(page, 'Các phiên bản', modelHome);
  await expect(link(page, 'Mô hình')).toBeFocused();
  await link(page, 'Các phiên bản').focus();
  await page.keyboard.press('Tab');
  await expect(link(page, 'Lịch sử quyết định')).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL('/mo-hinh/quyet-dinh');
  await expectPart(page, 'Lịch sử quyết định', decisionsHome(page));
});

test('Back, Forward and returning to Models preserve the last subpage and independent frames', async ({ page }) => {
  await page.goto('/');
  await expectPart(page, 'Dự báo', forecast);
  const filter = (name: string) => frame(page, name).contentFrame().getByRole('textbox');
  await filter('Dự báo').fill('forecast filter');
  await link(page, 'Mô hình').click();
  await expectPart(page, 'Các phiên bản', modelHome);
  await filter('Các phiên bản').fill('model filter');
  await link(page, 'Lịch sử quyết định').click();
  await expectPart(page, 'Lịch sử quyết định', decisionsHome(page));
  await expect(filter('Lịch sử quyết định')).toHaveValue('');
  await page.goBack();
  await expect(page).toHaveURL('/mo-hinh');
  await expectPart(page, 'Các phiên bản', modelHome);
  await expect(filter('Các phiên bản')).toHaveValue('model filter');
  await page.goForward();
  await expect(page).toHaveURL('/mo-hinh/quyet-dinh');
  await expectPart(page, 'Lịch sử quyết định', decisionsHome(page));
  await link(page, 'Dự báo').click();
  await expect(filter('Dự báo')).toHaveValue('forecast filter');
  await link(page, 'Mô hình').click();
  await expect(page).toHaveURL('/mo-hinh/quyet-dinh');
  await expectPart(page, 'Lịch sử quyết định', decisionsHome(page));
  await expect(page.locator('iframe')).toHaveCount(3);
});

test('MLflow links synchronize both ways, survive reload and reset on the active tab', async ({ page }) => {
  await page.goto('/mo-hinh/quyet-dinh');
  await expectPart(page, 'Lịch sử quyết định', decisionsHome(page));
  await frame(page, 'Lịch sử quyết định').contentFrame().getByRole('link', { name: 'Run details' }).click();
  await expect(page).toHaveURL('/mo-hinh/quyet-dinh#' + run);
  await page.reload();
  await expectPart(page, 'Lịch sử quyết định', `/mlflow/#${run}&${training}`);
  await expect(page).toHaveURL(`/mo-hinh/quyet-dinh#${run}&${training}`);
  await page.goto('/mo-hinh/quyet-dinh#/experiments/42/runs/def456');
  await expectPart(page, 'Lịch sử quyết định', `/mlflow/#/experiments/42/runs/def456?${training}`);
  await link(page, 'Mô hình').click();
  await expectPart(page, 'Lịch sử quyết định', decisionsHome(page));
  await expect(page).toHaveURL('/mo-hinh/quyet-dinh');
});

test('a name below Models opens its own first page, not the run opened from there earlier', async ({ page }) => {
  await page.goto('/mo-hinh');
  await expectPart(page, 'Các phiên bản', modelHome);
  await frame(page, 'Các phiên bản').contentFrame().getByRole('link', { name: 'Run details' }).click();
  await expect(page).toHaveURL('/mo-hinh#' + run);
  await sub(page).getByRole('link', { name: 'Lịch sử quyết định' }).click();
  await expectPart(page, 'Lịch sử quyết định', decisionsHome(page));
  await sub(page).getByRole('link', { name: 'Các phiên bản' }).click();
  await expectPart(page, 'Các phiên bản', modelHome);
  await expect(page).toHaveURL('/mo-hinh');
});

test('a model version bookmark stays on the registry', async ({ page }) => {
  const version = `/models/${model}/versions/7?${training}`;
  await page.goto('/mo-hinh#' + version);
  await expectPart(page, 'Các phiên bản', '/mlflow/#' + version);
  await expect(page).toHaveURL('/mo-hinh#' + version);
});

test('a night has no decision highlight and the bar follows internal MLflow links', async ({ page }) => {
  await page.goto('/mo-hinh#/experiments/63/runs/night');
  await expectPart(page, 'Mô hình', `/mlflow/#/experiments/63/runs/night?${training}`);
  await frame(page, 'Mô hình').contentFrame().getByRole('link', { name: 'Run details' }).click();
  await expect(sub(page).locator('[aria-current]')).toHaveText('Lịch sử quyết định');
});

test('a run bookmark opens Decisions, switching runs keeps only the section and isolates storage', async ({ page, baseURL }) => {
  await page.goto('/mo-hinh#' + run);
  await expectPart(page, 'Lịch sử quyết định', `/mlflow/#${run}&${training}`);
  const bookmark = `/mo-hinh/quyet-dinh#${run}&${training}`;
  await expect(page).toHaveURL(bookmark);
  await page.evaluate(() => localStorage.setItem('run-note', 'first'));
  await selector(page).selectOption({ label: 'Hồng cầu' });
  await expect(page).toHaveURL(otherOrigin + '/mo-hinh/quyet-dinh');
  await expectPart(page, 'Lịch sử quyết định', decisionsHome(page));
  await expect(selector(page)).toHaveValue(otherOrigin);
  expect(await page.evaluate(() => localStorage.getItem('run-note'))).toBeNull();
  await page.goBack();
  await expect(page).toHaveURL(bookmark);
  await expect(selector(page)).toHaveValue(new URL(baseURL!).origin);
  expect(await page.evaluate(() => localStorage.getItem('run-note'))).toBe('first');
});

test('a decision list without a saved view still shows the outcome, and keeps what a reader chose', async ({ page, backend }) => {
  backend.config.noView = true;
  const kept = () => page.evaluate(() => localStorage.getItem('MLflowLocalStorage-1.1-ExperimentPage-["42"]-ReactComponentState'));
  await page.goto('/mo-hinh/quyet-dinh');
  await expectPart(page, 'Lịch sử quyết định', `/mlflow/#/experiments/42/runs?${training}`);
  if (page.viewportSize()!.width < 600) return expect(await kept()).toBeNull();
  expect(JSON.parse((await kept())!).selectedColumns[0]).toBe('tags.`outcome`');
  await page.evaluate(() => localStorage.setItem('MLflowLocalStorage-1.1-ExperimentPage-["42"]-ReactComponentState', '{"mine":1}'));
  await page.reload();
  await expectPart(page, 'Lịch sử quyết định', `/mlflow/#/experiments/42/runs?${training}`);
  expect(await kept()).toBe('{"mine":1}');
});

test('unnamed MLflow resources open their lists without discovery', async ({ page, backend }) => {
  backend.config.model = '';
  backend.config.decisions = '';
  await page.goto('/mo-hinh');
  await expectPart(page, 'Các phiên bản', `/mlflow/#/models?${training}`);
  await link(page, 'Lịch sử quyết định').click();
  await expectPart(page, 'Mô hình', `/mlflow/#/experiments?${training}`);
  expect(backend.requests.filter(url => url.includes('/ajax-api/'))).toEqual([]);
});

for (const [path, lookup, name, message] of [
  ['/mo-hinh', registry, 'Các phiên bản', 'Chưa có mô hình nào được đăng ký.'],
  ['/mo-hinh/quyet-dinh', experiment, 'Lịch sử quyết định', 'Chưa có quyết định nào được ghi lại.'],
]) {
  test(`missing ${name} has its own empty state and retries discovery`, async ({ page }) => {
    await page.route(url => url.pathname + url.search === lookup, route =>
      route.fulfill({ status: 404, json: { error_code: 'RESOURCE_DOES_NOT_EXIST' } }), { times: 1 });
    await page.goto(path);
    await expect(page.getByRole('status')).toContainText(message);
    await expect(page.locator('iframe')).toHaveCount(0);
    await page.getByRole('button', { name: 'Thử lại' }).click();
    await expectPart(page, name, lookup === registry ? modelHome : decisionsHome(page));
    await expect(page).toHaveURL(path);
  });
}

const unavailable = 'Phần này chưa mở được. Các phần khác vẫn dùng được.';

test('a discovery outage is distinct from an empty registry and leaves other tabs usable', async ({ page }) => {
  await page.route(url => url.pathname + url.search === registry, route =>
    route.fulfill({ status: 503 }), { times: 1 });
  await page.goto('/mo-hinh');
  await expect(page.getByRole('status')).toContainText(unavailable);
  await link(page, 'Dự báo').click();
  await expectPart(page, 'Dự báo', forecast);
  await link(page, 'Mô hình').click();
  await expectPart(page, 'Các phiên bản', modelHome);
});

async function pauseClock(page: Page) {
  await page.clock.install({ time: new Date('2025-01-01T00:00:00Z') });
  await page.clock.pauseAt(new Date('2025-01-01T00:01:00Z'));
}

test('failed startup retries automatically only while the affected tab is visible', async ({ page, backend }) => {
  await pauseClock(page);
  await page.route(grafanaHealth, route => route.abort('internetdisconnected'), { times: 2 });
  await page.goto('/van-hanh');
  await expect(page.getByRole('status')).toContainText(unavailable);
  await expect(page.locator('iframe')).toHaveCount(0);
  await link(page, 'Dự báo').click();
  await expectPart(page, 'Dự báo', forecast);
  const checked = page.waitForResponse(forecastHealth);
  await page.clock.fastForward(15_000);
  await checked;
  await link(page, 'Vận hành').click();
  await expect(page.getByRole('status')).toContainText(unavailable);
  await page.clock.fastForward(15_000);
  await expectPart(page, 'Vận hành', dashboard);
  expect(backend.requests.filter(url => url.startsWith(operations))).toHaveLength(1);
});

for (const [path, health, name, address] of [
  ['/', forecastHealth, 'Dự báo', forecast],
  ['/van-hanh', grafanaHealth, 'Vận hành', dashboard],
]) {
  test(`${name} tolerates one missed check, warns on two and recovers without a reload`, async ({ page }) => {
    await pauseClock(page);
    await page.goto(path);
    await expectPart(page, name, address);
    const filter = frame(page, name).contentFrame().getByRole('textbox');
    await filter.fill('preserve me');
    await page.route(health, route => route.abort('internetdisconnected'), { times: 2 });
    const failed = page.waitForEvent('requestfailed', request => new URL(request.url()).pathname === health);
    await page.clock.fastForward(15_000);
    await failed;
    await expect(page.getByRole('status')).toBeHidden();
    await expect(frame(page, name)).toBeVisible();
    await page.clock.fastForward(15_000);
    const stale = path === '/' ? '' : 'Những gì đang hiện có thể đã cũ. ';
    await expect(page.getByRole('status')).toHaveText(`Mất kết nối với phần này. ${stale}Đang thử lại.`);
    await expect(frame(page, name)).toBeVisible({ visible: path !== '/' });
    await page.clock.fastForward(15_000);
    await expectPart(page, name, address);
    await expect(filter).toHaveValue('preserve me');
  });
}

test('a slow frame can finish in the background without switching tabs or opening twice', async ({ page, backend }) => {
  await pauseClock(page);
  await page.goto('/');
  await expectPart(page, 'Dự báo', forecast);
  let release!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  await page.route(url => url.pathname === operations, async route => {
    await gate;
    await route.fallback();
  });
  const loading = page.waitForRequest(dashboard);
  await link(page, 'Vận hành').click();
  await loading;
  try {
    await expect(page.getByRole('status')).toHaveText('Đang mở vận hành…');
    await page.clock.fastForward(12_000);
    await expect(page.getByRole('status')).toContainText('Phần này đang mở chậm hơn thường lệ.');
    await link(page, 'Dự báo').click();
    await link(page, 'Vận hành').click();
    await expect(page.getByRole('status')).toContainText('Phần này đang mở chậm hơn thường lệ.');
    await link(page, 'Dự báo').click();
  } finally {
    release();
  }
  await expect(frame(page, 'Vận hành')).not.toHaveClass('opening');
  await expect(page).toHaveURL('/');
  await expectPart(page, 'Dự báo', forecast);
  await expect(frame(page, 'Vận hành')).toBeHidden();
  await link(page, 'Vận hành').click();
  await expectPart(page, 'Vận hành', dashboard);
  expect(backend.requests.filter(url => url === grafanaHealth)).toHaveLength(1);
  expect(backend.requests.filter(url => url.startsWith(operations))).toHaveLength(1);
});
