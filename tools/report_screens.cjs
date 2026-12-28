// From a separate copy of the O2 Zenodo replay through 2019-11-30 (policy C).
// Mount ops/...-data/received.csv as the entry feed, so today's row is still due.
// Start only the six local services, with the ports below and entry user demo.
// Use the replay dates as Grafana's range. Allow Prometheus five minutes to collect data.
// Run from an empty directory with ENTRY_PASSWORD set and NODE_PATH pointing to
// tests/e2e/node_modules (npm ci in tests/e2e, then npx playwright install chromium).
const assert = require('node:assert/strict');
const { chromium, expect } = require('@playwright/test');

const local = 'http://127.0.0.1:';
const run = 'cb9c063fab434d9bbee3a1a3613d726f';

async function pageAt(browser, address, width, height = 2048) {
  const url = new URL(local + address);
  const page = await browser.newPage({
    viewport: { width, height }, deviceScaleFactor: 2, colorScheme: 'light',
    timezoneId: 'UTC', serviceWorkers: 'block',
  });
  await page.route('**/*', route => new URL(route.request().url()).origin === url.origin
    ? route.continue() : route.abort());
  await page.goto(url.href);
  return page;
}

async function crop(name, first, last = first) {
  const page = first.page();
  await page.mouse.move(0, 0);
  await page.evaluate(() => document.fonts.ready);
  const a = await first.boundingBox(), b = await last.boundingBox();
  const clip = { x: a.x, y: a.y, width: b.x + b.width - a.x, height: b.y + b.height - a.y };
  assert(clip.y >= 0 && clip.y + clip.height <= page.viewportSize().height);
  await page.screenshot({ path: name + '.png', clip, animations: 'disabled' });
}

async function forecast(browser) {
  const page = await pageAt(browser, '28501/', 860, 3600);
  await page.getByText('Dự báo nhu cầu tiểu cầu').waitFor();
  const card = page.locator('.bc');
  await expect(card).toContainText('30/11/2019');
  await expect(card.locator('[data-date]')).toHaveCount(28);
  await crop('web-du-bao', card);
  await page.getByText('Xem theo tháng', { exact: true }).click();
  await page.locator('.bm').waitFor();
  const table = page.getByRole('table').filter({ hasText: 'Ngày ngoài mức' });
  await expect(table.locator('tbody tr')).toHaveCount(11);
  await table.scrollIntoViewIfNeeded();
  await crop('web-thang', table);
  await page.close();
}

async function entry(browser) {
  const page = await pageAt(browser, '28600/', 680);
  await expect(page.locator('h1')).toHaveText('Nhập số túi tiểu cầu đã dùng');
  await page.fill('#name', 'demo');
  await page.fill('#password', process.env.ENTRY_PASSWORD);
  await page.press('#password', 'Enter');
  const gaps = page.locator('div.card');
  const form = page.locator('form[action=save]');
  await expect(gaps).toContainText('Chưa nhập: 30/11/2019');
  await expect(gaps).toContainText('01/03/2019');
  await page.fill('#emergency', '0');
  await page.fill('#regular', '102');
  await page.locator('#regular').blur();
  await crop('nhap-ngay', gaps, form);

  await page.locator('summary').click();
  await page.fill('#rows', 'ngay,cap_cuu,thuong\n29/11/2019,2,-102\n30/11/2019,0,102');
  await page.getByText('Lưu tất cả').click();
  await expect(page.locator('#feedback')).toContainText('1 dòng cần sửa');
  await page.locator('#rows').blur();
  await crop('nhap-bang', page.locator('#feedback'), page.locator('#rows'));

  await page.fill('#emergency', '0');
  await page.fill('#regular', '0');
  await form.getByRole('button').click();
  await expect(page.locator('.ask')).toContainText('Cần xác nhận, chưa lưu');
  await crop('nhap-xac-nhan', page.locator('.ask'));
  await page.close();
}

async function grafana(browser) {
  // Grafana stacks the panels at this width, keeping the legends legible in print.
  const page = await pageAt(browser, '29337/d/bloodcast-operations/operations?theme=light&kiosk', 766, 3500);
  const panel = title => page.locator('section').filter({ has: page.getByRole('heading', { name: title }) });
  const alerts = panel(/^Forecast quality alerts/);
  await expect(panel('Environment')).toContainText('Prod · 2019-11-30', { timeout: 30000 });
  await expect(alerts).toContainText('demand has shifted');
  await crop('grafana-trang-thai', panel('Pipeline'), alerts);
  const psi = panel(/^Shift of demand/);
  await psi.locator('canvas').first().waitFor();
  await expect(psi).toContainText('warning above');
  await crop('grafana-chat-luong', panel(/^Inside the range/), psi);

  await page.goto(local + '29337/d/bloodcast/service?theme=light&kiosk&from=now-5m&to=now');
  await expect(panel('Operational store')).toContainText('readable', { timeout: 30000 });
  const latency = panel(/^Slowest/);
  await expect(latency).toContainText('/metrics');
  await crop('grafana-dich-vu', panel('API'), latency);
  await page.close();
}

async function training(browser) {
  const page = await pageAt(browser, '29537/#/experiments/1/runs/' + run, 1520);
  await page.getByRole('button', { name: 'Close', exact: true }).click();
  await expect(page.locator('body')).toContainText('Zenodo 14651033');
  const table = page.getByRole('table').filter({ hasText: 'selected_columns' });
  await expect(table).toContainText('Quantile regression');
  await expect(table).toContainText('c63ac4afb153178bc4648e60bba1c6736f87c509e202d7115083381bfaa64e96');
  await table.getByText('selected_columns').scrollIntoViewIfNeeded();
  await crop('mlflow-huan-luyen', table);
  await page.close();
}

async function main() {
  const state = await (await fetch(local + '28000/state', { redirect: 'error' })).json();
  assert.equal(state.target_series, 'platelet_total');
  assert.match(state.display.data_source, /Zenodo 14651033/);
  assert.equal(state.policy.kind, 'pool');
  assert.equal(state.run_mode, 'replay');
  assert.equal(state.last_run_day, '2019-11-30');
  const browser = await chromium.launch();
  try {
    await forecast(browser);
    await entry(browser);
    await grafana(browser);
    await training(browser);
  } finally {
    await browser.close();
  }
}

main();
