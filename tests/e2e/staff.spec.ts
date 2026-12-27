import { expect, test, type Page } from '@playwright/test';
import { serve } from './serve';

// A copy of the public model pool store of 2019; those tests are skipped without it.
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
  expect(lines).toBe(1); // the range never breaks
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
}

for (const kind of ['calm', 'warning']) test.describe(kind, () => {
  const at = serve(kind);

  test('the number, the error and the range stand on the first screen', async ({ page }) => {
    await page.goto(at.page);
    await expect(page.getByText('Lần đầu xem trang này?')).toBeVisible();
    await firstScreen(page);
    await expect(page.locator('.bc .f')).toContainText(kind === 'warning' ? 'Cần kiểm tra thêm' : 'Chưa có cảnh báo sai số');
    await expect(page.locator('.bc .range')).toContainText(kind === 'warning' ? 'Mục tiêu: 8 trong 10' : 'Khoảng 8 trong 10');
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
    await expect(page.locator('.bm')).toContainText('Chưa có số ngày 01/03.');
    await expect(page.locator('.bm tr', { hasText: '01/03' }).locator('td')).toHaveText(['–', '71', '44 – 108', 'chưa có số', '–']);
    await expect(page.locator('.bm .d')).toBeFocused();
    const cut = await page.locator('.bm table').evaluate(table => {
      for (let e: HTMLElement | null = table as HTMLElement; e && e.dataset.testid !== 'stMain'; e = e.parentElement)
        if (/auto|scroll/.test(getComputedStyle(e).overflowY) && e.scrollHeight > e.clientHeight + 1) return e.className;
      return null;
    });
    expect(cut).toBeNull();
    await expect(page.getByTestId('stDataFrame')).toHaveCount(0);
    // One way to choose, and it works with the keyboard: the reader lands at the days.
    await expect(page.locator('select')).toHaveCount(0);
    await page.getByRole('button', { name: /^11\/2018/ }).focus();
    await page.keyboard.press('Enter');
    await expect(page.locator('.bm')).toContainText('Tháng 11/2018');
    await expect.poll(() => top(page, '.bm')).toBeLessThan(40);
    await expect(page.locator('.bm .d')).toBeFocused();
  });

  for (const width of [320, 360, 390, 1440]) test(`every day is one line at ${width} px, and the tiles stand level`, async ({ page, hasTouch }) => {
    await page.setViewportSize({ width, height: 800 });
    await page.goto(at.page);
    const days = page.locator('.bc .p label');
    await expect(days).toHaveCount(28);
    const boxes = await days.evaluateAll(labels => labels.map(label => label.getBoundingClientRect()));
    if (width < 560) {
      expect(Math.min(...boxes.map(box => box.width))).toBeGreaterThanOrEqual(32);
      expect(boxes[7].top).toBeGreaterThan(boxes[6].top);
      await expect(days.nth(7)).toHaveAttribute('data-date', '10/12');
      await press(page, days.nth(7), !!hasTouch);
      await expect(page.locator('.bc .t:visible')).toContainText('10/12: đã dùng');
    } else expect(boxes[27].top).toBe(boxes[0].top);
    await openMonths(page, !!hasTouch);
    await press(page, page.getByRole('button', { name: /^03\/2018/ }), !!hasTouch);
    await expect(page.locator('.bm')).toContainText('Tháng 03/2018');
    const seen = await page.locator('.bm').evaluate(month => {
      const text = (e: Element) => { const r = document.createRange(); r.selectNodeContents(e); return r.getBoundingClientRect(); };
      const rows = [...month.querySelectorAll('tbody tr')].map(row => [...row.children].map(text));
      return {
        lines: Math.max(...rows.flat().map(box => box.height)), wide: month.querySelector('table')!.scrollWidth - month.clientWidth,
        uneven: Math.max(...rows.map(row => Math.max(...row.map(box => box.bottom)) - Math.min(...row.map(box => box.bottom)))),
        numbers: Math.min(...rows.flatMap(row => [row[2].left - row[1].right, row[3].left - row[2].right])),
        gap: Math.min(...rows.map(row => row[4].left - row[3].right)),
      };
    });
    expect(seen.lines).toBeLessThan(24); // one line of text
    expect(seen.uneven).toBeLessThan(4);
    expect(seen.numbers).toBeGreaterThanOrEqual(8);
    expect(seen.gap).toBeGreaterThanOrEqual(12);
    expect(seen.wide).toBeLessThanOrEqual(0);
    await expect(page.locator('.bm .d')).toBeFocused();
    await page.mouse.wheel(0, 400);
    await expect.poll(() => top(page, '.bm tbody')).toBeLessThan(0);
    await expect(page.locator('.bm thead')).toContainText('Đã dùng (túi)');
    await expect(page.locator('.bm thead')).toBeInViewport({ ratio: 1 });
    const [error, range] = await page.locator('.bc .error .n, .bc .range .n').evaluateAll(tiles => tiles.map(e => e.getBoundingClientRect().top));
    expect(Math.abs(error - range)).toBeLessThan(1);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
  });

  test('on a phone every bar is nearer to its own date than to the date of the week before', async ({ page, isMobile }) => {
    test.skip(!isMobile, 'one row on a wide screen');
    await page.goto(at.page);
    await expect(page.locator('.bc .p label')).toHaveCount(28);
    const places = await page.locator('.bc .p label').evaluateAll(days => days.map(day => {
      const [bar, box] = [day.querySelector('i')!.getBoundingClientRect(), day.getBoundingClientRect()];
      return { above: bar.top, below: box.bottom - 18 - bar.bottom, end: box.bottom };
    }));
    for (const [n, day] of places.entries()) if (n >= 7) expect(day.above - places[n - 7].end).toBeGreaterThan(day.below);
  });

  test('a day of the strip shows its numbers when pointed at, tapped or reached with the keys', async ({ page, hasTouch }) => {
    await page.goto(at.page);
    const days = page.locator('.bc .p label'), said = page.locator('.bc .t:visible');
    await expect(days).toHaveCount(28);
    await expect(said).toHaveCount(0);
    const low = '22/12: đã dùng 40 túi, dự kiến 75, mức 44 – 108, thấp hơn';
    if (hasTouch) for (const n of [18, 20, 5, 19]) { // each time the day under the finger, also where its mark is drawn lower
      await days.nth(n).tap();
      await expect(page.locator('.bc .p input').nth(n)).toBeChecked();
    } else await days.nth(19).hover();
    await expect(said).toHaveText([low]);
    await days.nth(19).click();
    await page.mouse.move(0, 0);
    await expect(said).toHaveText([low]);
    await page.keyboard.press('ArrowRight');
    await expect(page.getByRole('radio', { name: /^23\/12: / })).toBeFocused();
    await expect(said).toContainText('23/12: đã dùng');
    const [text, legend] = [await said.boundingBox(), await page.locator('.bc .k').boundingBox()];
    expect(text!.y + text!.height).toBeLessThanOrEqual(legend!.y); // it has its own place and covers nothing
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
    await expect(page.locator('.bc .f .n')).toHaveText('91 túi');
    await expect(page.locator('.bc .range .n')).toHaveText('59 – 124 túi');
    await expect(page.locator('.bc .error .n')).toHaveText('26,8 túi');
    await openMonths(page, !!hasTouch);
    await page.setViewportSize({ width: 320, height: 720 });
    const overflow = () => page.locator('.bm').evaluate(month => month.querySelector('table')!.scrollWidth - month.clientWidth);
    expect(await overflow()).toBeLessThanOrEqual(0);
    await press(page, page.getByRole('button', { name: /^03\/2019/ }), !!hasTouch);
    await expect(page.locator('.bm')).toContainText('Tháng 03/2019');
    expect(await overflow()).toBeLessThanOrEqual(0);
    await expect(page.getByText('còn tùy mức đã báo tháng đó rộng hay hẹp')).toBeVisible();
    await press(page, page.getByRole('button', { name: /^02\/2019/ }), !!hasTouch);
    await expect(page.locator('.bm')).toContainText('Tháng 02/2019');
    await expect(page.locator('.bm .note')).toContainText('số đã dùng trừ số dự kiến');
    await expect(page.locator('.st-key-bc_month tr', { hasText: '02/2019' }).locator('td').nth(1)).toHaveText('22,7');
    for (const [month, day, cells] of [['11/2019', '22/11', ['119', '95', '72 – 119', '✓trong mức', '+24']], ['08/2019', '15/08', ['112', '83', '61 – 101', '▲cao hơn', '+29']],
      ['07/2019', '24/07', ['64', '86', '65 – 103', '▼thấp hơn', '−22']]] as const) {
      await press(page, page.getByRole('button', { name: new RegExp('^' + month) }), !!hasTouch);
      await expect(page.locator('.bm')).toContainText('Tháng ' + month);
      await expect(page.locator('.bm tr', { hasText: day }).locator('td')).toHaveText([...cells]);
      if (month === '11/2019') await expect(page.locator('.st-key-bc_month tr', { hasText: month }).locator('td')).toHaveText(['2.947', '13,7', '6']);
    }
  });
});

test.describe('platelets 2019, presenter', () => {
  test.skip(!store, 'STAFF_STORE is not set');
  const at = serve('overlay', ...(store ? [`store=${store}`] : []));

  async function pick(page: Page, day: string) {
    await page.goto(at.page);
    await page.locator('summary', { hasText: 'Xem ngày khác' }).click();
    await page.getByTestId('stDateInputField').getByRole('spinbutton').first().click();
    await page.keyboard.type(day);
    await page.keyboard.press('Enter');
    await expect(page.locator('.bc .when', { hasText: `${day.slice(0, 2)}/${day.slice(2, 4)}/${day.slice(4)}` })).toBeVisible();
    await expect(page.locator('.bc')).toHaveCount(1); // the page of the current day is gone
  }

  for (const [day, says] of [['01012019', 'Chưa đủ ngày để nhận xét'], ['28012019', 'Chưa đủ ngày để nhận xét'], ['15112019', 'Chưa có cảnh báo sai số'],
    ['29012019', 'Cần kiểm tra thêm28 ngày gần nhất dự báo sai nhiều hơn bình thường'],
    ['02032019', 'Cần kiểm tra thêm28 ngày gần nhất dự báo sai nhiều hơn bình thườngChưa có số của hôm qua (01/03)']]) test(`${day} says what was known`, async ({ page }) => {
    await pick(page, day);
    await expect(page.locator('.bc .f .x')).toHaveText(says);
  });

  test('31/07 does not warn', async ({ page }) => {
    await pick(page, '31072019');
    await expect(page.locator('.bc .f')).toContainText('Chưa có cảnh báo');
    await expect(page.locator('.bc .error')).toContainText('9,0');
  });
});
