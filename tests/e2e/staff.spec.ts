import { expect, test, type Page } from '@playwright/test';
import { serve } from './serve';

// A copy of the public platelet store of 2019; those tests are skipped without it.
const store = process.env.STAFF_STORE;

const press = (page: Page, what: ReturnType<Page['locator']>, touch: boolean) => (touch ? what.tap() : what.click());

async function openMonths(page: Page, touch: boolean) {
  await press(page, page.locator('.st-key-bc_month summary'), touch);
  await expect(page.locator('.bm')).toBeVisible();
}

const top = (page: Page, where: string) => page.locator(where).evaluate(e => e.getBoundingClientRect().top);

async function firstScreen(page: Page) {
  for (const place of ['.bc .f', '.bc .error', '.bc .range']) await expect(page.locator(place)).toBeInViewport({ ratio: 1 });
  const lines = await page.locator('.bc .range .n').evaluate(e => { const r = document.createRange(); r.selectNodeContents(e.firstChild!); return r.getClientRects().length; });
  expect(lines).toBe(1); // "57 – 120" never breaks
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
}

for (const kind of ['calm', 'warning']) test.describe(kind, () => {
  const at = serve(kind);

  test('the number, the error and the range stand on the first screen', async ({ page }) => {
    await page.goto(at.page);
    await expect(page.getByText('Lần đầu xem trang này?')).toBeVisible();
    await firstScreen(page);
    await expect(page.locator('.bc .f')).toContainText(kind === 'warning' ? 'Cần kiểm tra thêm' : 'Chưa có cảnh báo');
    await expect(page.locator('.bc .range')).toContainText(kind === 'warning' ? 'mục tiêu: 8 trong 10' : 'khoảng 8 trong 10');
  });
});

test.describe('months', () => {
  const at = serve();

  test('a month opens in view, whole and without a box that scrolls', async ({ page, hasTouch }) => {
    await page.goto(at.page);
    await openMonths(page, !!hasTouch);
    await expect.poll(() => top(page, '.st-key-bc_month summary')).toBeLessThan(40);
    await press(page, page.getByRole('button', { name: /^03\/2018/ }), !!hasTouch);
    await expect(page.locator('.bm')).toContainText('Tháng 03/2018');
    await expect.poll(() => top(page, '.bm')).toBeLessThan(40);
    expect(await top(page, '.bm')).toBeGreaterThanOrEqual(0);
    await expect(page.locator('.bm tbody tr')).toHaveCount(31);
    await expect(page.locator('.bm')).toContainText('30/31 ngày có số. Không tính 01/03 vì chưa có số.');
    const cut = await page.locator('.bm table').evaluate(table => {
      for (let e: HTMLElement | null = table as HTMLElement; e && e.dataset.testid !== 'stMain'; e = e.parentElement)
        if (/auto|scroll/.test(getComputedStyle(e).overflowY) && e.scrollHeight > e.clientHeight + 1) return e.className;
      return null;
    });
    expect(cut).toBeNull();
    await expect(page.getByTestId('stDataFrame')).toHaveCount(0);
    await page.getByLabel('Mở tháng').selectOption('11/2018');
    await expect(page.locator('.bm')).toContainText('Tháng 11/2018');
    await expect.poll(() => top(page, '.bm')).toBeLessThan(40);
  });
});

test.describe('presenter', () => {
  const at = serve('overlay');

  test('picks a day by typing it, and stays on the current day until then', async ({ page }) => {
    await page.goto(at.page);
    await page.locator('summary', { hasText: 'Xem ngày khác' }).click();
    const field = page.getByTestId('stDateInputField');
    await expect(field).toBeVisible();
    await expect(page.locator('.bc .when')).toContainText('31/12/2018');
    await expect(page.getByText('đã chạy hết')).toHaveCount(0);
    await field.getByRole('spinbutton').first().click();
    await page.keyboard.type('15082018');
    await page.keyboard.press('Enter');
    await expect(page.locator('.bc .when', { hasText: '15/08/2018' })).toBeVisible();
    await expect(page.locator('.bc')).toHaveCount(1); // the page of the current day is gone
  });
});

test.describe('platelets 2019', () => {
  test.skip(!store, 'STAFF_STORE is not set');
  const at = serve(...(store ? [`store=${store}`] : []));

  test('31/12 warns, and the months hold the known numbers', async ({ page, hasTouch }) => {
    await page.goto(at.page);
    await firstScreen(page);
    await expect(page.locator('.bc .f')).toContainText('28 ngày gần nhất dự báo sai nhiều hơn bình thường');
    await expect(page.locator('.bc .range .n')).toHaveText('57 – 120 túi');
    await openMonths(page, !!hasTouch);
    for (const [month, day, cells] of [['11/2019', '22/11', ['119', '90', '67 – 118', '▲cao hơn', '29']], ['08/2019', '15/08', ['112', '78', '62 – 98', '▲cao hơn', '34']],
      ['07/2019', '15/07', ['62', '75', '63 – 91', '▼thấp hơn', '13']]] as const) {
      await page.getByLabel('Mở tháng').selectOption(month);
      await expect(page.locator('.bm')).toContainText('Tháng ' + month);
      await expect(page.locator('.bm tr', { hasText: day }).locator('td')).toHaveText([...cells]);
      if (month === '11/2019') for (const said of ['2.947 túi', '13,6 túi', '6 ngày', '30/30 ngày có số']) await expect(page.locator('.bm dl')).toContainText(said);
    }
  });
});

test.describe('platelets 2019, presenter', () => {
  test.skip(!store, 'STAFF_STORE is not set');
  const at = serve('overlay', ...(store ? [`store=${store}`] : []));

  test('31/07 does not warn', async ({ page }) => {
    await page.goto(at.page);
    await page.locator('summary', { hasText: 'Xem ngày khác' }).click();
    await page.getByTestId('stDateInputField').getByRole('spinbutton').first().click();
    await page.keyboard.type('31072019');
    await page.keyboard.press('Enter');
    await expect(page.locator('.bc .when', { hasText: '31/07/2019' })).toBeVisible();
    await expect(page.locator('.bc')).toHaveCount(1); // the page of the current day is gone
    await expect(page.locator('.bc .f')).toContainText('Chưa có cảnh báo');
    await expect(page.locator('.bc .error')).toContainText('8,5');
  });
});
