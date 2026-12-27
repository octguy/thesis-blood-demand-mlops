import { join } from 'node:path';
import { expect, test, type FrameLocator, type Page } from '@playwright/test';
import { serve } from './serve';

const shots = process.env.TOUR_SHOTS; // a folder for a picture of every step
const places = ['.bc .f', '.bc .error', '.bc .range', '.st-key-bc_month summary'];
type Where = Page | FrameLocator;

const startButton = (on: Where) => on.getByRole('button', { name: 'Hướng dẫn nhanh' });
const panel = (on: Where) => on.getByRole('dialog', { name: 'Hướng dẫn nhanh' });
const button = (on: Where, name: string) => panel(on).getByRole('button', { name, exact: true });

/** The place is on screen, the ring is around it, and the panel does not cover it. */
async function pointsAt(on: Where, place: string) {
  await expect(async () => {
    const boxes = await on.locator(place).evaluate((element, at) => {
      const ring = document.querySelector('.st-key-bc_tour')!;
      const inside = (name: string): Element => {
        for (const host of [ring, ...ring.querySelectorAll('*')]) {
          const found = host.shadowRoot?.querySelector(name);
          if (found) return found;
        }
        throw new Error(name + at);
      };
      const box = (e: Element) => { const { top, bottom, left, right } = e.getBoundingClientRect(); return { top, bottom, left, right }; };
      return { place: box(element), ring: box(inside('.ring')), panel: box(inside('.panel')), width: innerWidth, height: innerHeight };
    }, place);
    const { place: target, ring, panel: card, width, height } = boxes;
    expect(target.top).toBeGreaterThanOrEqual(0);
    expect(target.bottom).toBeLessThanOrEqual(height);
    expect(ring.top).toBeLessThanOrEqual(target.top);
    expect(ring.bottom).toBeGreaterThanOrEqual(target.bottom);
    expect(ring.left).toBeLessThanOrEqual(target.left);
    expect(ring.right).toBeGreaterThanOrEqual(target.right - 1);
    expect(card.top >= target.bottom || card.bottom <= target.top).toBe(true);
    expect(card.top).toBeGreaterThanOrEqual(0);
    expect(card.bottom).toBeLessThanOrEqual(height);
    expect(card.left).toBeGreaterThanOrEqual(0);
    expect(card.right).toBeLessThanOrEqual(width);
  }).toPass({ timeout: 5_000 });
}

test.describe('hospital staff', () => {
  const at = serve();

  test('the first visit offers the tour once and covers nothing', async ({ page }, info) => {
    await page.goto(at.page);
    const offer = page.getByText('Lần đầu xem trang này?');
    await expect(offer).toBeVisible();
    await expect(panel(page)).toBeHidden(); // never starts by itself
    await expect(page.locator('.bc .f .n')).toBeInViewport({ ratio: 1 });
    const [asked, number] = [await offer.boundingBox(), await page.locator('.bc .f').boundingBox()];
    expect(asked!.y + asked!.height).toBeLessThanOrEqual(number!.y);
    if (shots) await page.screenshot({ path: join(shots, `${info.project.name}-first-visit.png`) });
    await page.getByRole('button', { name: 'Bỏ qua' }).click();
    await expect(offer).toBeHidden();
    await expect(startButton(page)).toBeFocused();
    await page.reload();
    await expect(startButton(page)).toBeVisible();
    await expect(offer).toBeHidden();
    await expect(page.getByText('Định nghĩa kỹ thuật')).toHaveCount(0);
    await expect(page.getByText('Cách đọc')).toHaveCount(0);
  });

  for (const theme of ['light', 'dark'] as const) {
    test(`goes through, closes and replays (${theme})`, async ({ page }, info) => {
      const outside: string[] = [];
      page.on('request', request => { if (!/^(blob|data):/.test(request.url()) && !request.url().startsWith(at.page)) outside.push(request.url()); });
      await page.emulateMedia({ colorScheme: theme });
      await page.goto(at.page);
      if (info.project.name === 'mobile') await startButton(page).tap(); else await startButton(page).click();
      for (const [n, place] of places.entries()) {
        await expect(panel(page)).toContainText(`${n + 1}/4`);
        await pointsAt(page, place);
        if (shots) await page.screenshot({ path: join(shots, `${info.project.name}-${theme}-step${n + 1}.png`) });
        if (n < 3) await button(page, 'Tiếp').click();
      }
      await expect(panel(page)).toContainText('Muốn xem lịch sử dự đoán, mở Xem theo tháng.');
      await button(page, 'Quay lại').click();
      await expect(panel(page)).toContainText('3/4');
      await button(page, 'Đóng hướng dẫn').click();
      await expect(panel(page)).toBeHidden();
      await expect(startButton(page)).toBeFocused();
      await expect(page.getByText('Lần đầu xem trang này?')).toBeHidden();
      await startButton(page).click();
      await expect(panel(page)).toContainText('1/4');
      expect(outside).toEqual([]);
    });
  }

  test('step four points to the control even with the month open', async ({ page }) => {
    await page.goto(at.page);
    await page.locator(places[3]).click();
    await expect(page.locator('.bm')).toBeVisible();
    await startButton(page).click();
    for (let n = 0; n < 3; n++) await button(page, 'Tiếp').click();
    await pointsAt(page, places[3]);
  });

  test('works with the keyboard alone', async ({ page }) => {
    await page.goto(at.page);
    await expect(startButton(page)).toBeVisible();
    for (let n = 0; n < 15 && !await startButton(page).evaluate(e => (e.getRootNode() as ShadowRoot).activeElement === e); n++)
      await page.keyboard.press('Tab');
    await page.keyboard.press('Enter');
    await expect(button(page, 'Tiếp')).toBeFocused();
    await page.keyboard.press('Tab');
    await expect(button(page, 'Đóng hướng dẫn')).toBeFocused(); // goes round inside the panel
    await page.keyboard.press('Shift+Tab');
    for (let n = 2; n <= 4; n++) {
      await page.keyboard.press('Enter');
      await expect(panel(page)).toContainText(`${n}/4`);
    }
    await page.keyboard.press('Escape');
    await expect(panel(page)).toBeHidden();
    await expect(startButton(page)).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(panel(page)).toContainText('1/4');
  });

  test('stays on the same step when the page draws itself again', async ({ page }) => {
    await page.goto(at.page);
    await startButton(page).click();
    await button(page, 'Tiếp').click();
    await button(page, 'Tiếp').click();
    const before = await page.locator('.bc .f .n').textContent();
    await fetch(at.api + '/change', { method: 'POST' });
    await expect(page.locator('.bc .f .n')).not.toHaveText(before!); // the poll saw new numbers and ran the whole page again
    await expect(panel(page)).toContainText('3/4');
    await expect(button(page, 'Tiếp')).toBeFocused();
    await pointsAt(page, places[2]);
    await button(page, 'Tiếp').click();
    await pointsAt(page, places[3]);
    await page.locator('.st-key-bc_month summary').click(); // a rerun by the reader: the tour does not block the page
    await expect(page.locator('.bm')).toBeAttached();
    await expect(panel(page)).toContainText('4/4');
    await button(page, 'Xong').click();
    await expect(startButton(page)).toBeFocused();
  });

  test('works without browser storage', async ({ page }) => {
    await page.addInitScript(() => Object.defineProperty(window, 'localStorage', { get() { throw new Error('blocked'); } }));
    await page.goto(at.page);
    await page.getByRole('button', { name: 'Bỏ qua' }).click();
    await expect(page.getByText('Lần đầu xem trang này?')).toBeHidden();
    await startButton(page).click();
    await pointsAt(page, places[0]);
  });

  test('works inside the frame of the bar', async ({ page }) => {
    await page.route('**/bar-for-test', route => route.fulfill({ contentType: 'text/html', body:
      '<!doctype html><meta name="viewport" content="width=device-width"><body style="margin:0;display:flex;flex-direction:column;height:100dvh"><nav style="height:56px">bar</nav><iframe style="flex:1;border:0;width:100%" src="/?embed=true&embed_options=light_theme"></iframe>' }));
    await page.goto(at.page + '/bar-for-test');
    const inside = page.frameLocator('iframe');
    await startButton(inside).click();
    for (const [n, place] of places.entries()) {
      await pointsAt(inside, place);
      if (n < 3) await button(inside, 'Tiếp').click();
    }
    await page.keyboard.press('Escape');
    await expect(panel(inside)).toBeHidden();
  });
});

test.describe('presenter', () => {
  const at = serve('overlay');

  test('has the tour and the technical definitions', async ({ page }) => {
    await page.goto(at.page);
    await expect(page.getByText('Định nghĩa kỹ thuật')).toBeVisible();
    await expect(page.getByText('Xem ngày khác')).toBeVisible();
    await startButton(page).click();
    for (const [n, place] of places.entries()) {
      await pointsAt(page, place);
      if (n < 3) await button(page, 'Tiếp').click();
    }
    await button(page, 'Xong').click();
    await expect(startButton(page)).toBeFocused();
  });
});
