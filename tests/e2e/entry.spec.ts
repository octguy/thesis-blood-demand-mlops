import { expect, test as base, type Page } from '@playwright/test';
import { spawn } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { once } from 'node:events';
import { resolve, delimiter } from 'node:path';
import { createInterface } from 'node:readline';

const test = base.extend<{ desk: string }>({
  desk: async ({ page }, use) => {
    const password = randomUUID();
    const server = spawn(process.env.PYTHON || 'python3', ['tests/e2e/entry_server.py'], {
      cwd: resolve(__dirname, '../..'),
      env: { ...process.env, TEST_PASSWORD: password, PYTHONPATH: ['src', 'tests'].join(delimiter),
        OMP_NUM_THREADS: '1', OPENBLAS_NUM_THREADS: '1', MLFLOW_DISABLE_TELEMETRY: 'true', MLFLOW_DISABLE_AGENT_HINT: '1' },
      stdio: ['ignore', 'pipe', 'inherit'],
    });
    const closed = once(server, 'close');
    try {
      const lines = createInterface({ input: server.stdout });
      const { value: port } = await lines[Symbol.asyncIterator]().next();
      expect(port).toMatch(/^\d+$/);
      await page.goto('http://127.0.0.1:' + port);
      await use(password);
    } finally {
      server.kill();
      await closed;
    }
  },
});

async function login(page: Page, password: string) {
  await page.getByLabel('Tên đăng nhập').fill('lan');
  await page.getByLabel('Mật khẩu').fill(password);
  await page.getByRole('button', { name: 'Đăng nhập' }).click();
}
async function enter(page: Page, emergency: string, regular: string) {
  await page.getByLabel('Cấp cứu (túi)').fill(emergency);
  await page.getByLabel('Thường (túi)').fill(regular);
  await page.getByRole('button', { name: 'Lưu', exact: true }).click();
}

test('sign-in, logout and reload protect the entry log', async ({ page, desk }) => {
  await login(page, 'wrong');
  await expect(page.getByText(/Tên hoặc mật khẩu không đúng/)).toBeVisible();
  await expect(page.getByRole('table')).toHaveCount(0);
  await login(page, desk);
  await expect(page.getByRole('table')).toBeVisible();
  await page.getByRole('button', { name: /Đăng xuất/ }).click();
  await page.reload();
  await expect(page.getByLabel('Mật khẩu')).toBeVisible();
  await expect(page.getByRole('table')).toHaveCount(0);
});

test('save, reject duplicate, require correction reason and preserve history', async ({ page, desk }) => {
  await login(page, desk);
  await expect(page.getByLabel('Ngày (ngày/tháng/năm)')).toHaveValue('03/01/2019');
  await enter(page, '7', '20');
  const rows = page.getByRole('table').getByRole('row');
  await expect(page.getByText(/^Đã lưu /)).toBeVisible();
  await expect(rows).toHaveCount(2);
  await page.reload();
  await expect(rows.nth(1)).toContainText('27 (7 + 20)');
  await expect(page.locator('#saved')).toContainText('27 (cấp cứu 7, thường 20)');
  await page.getByLabel('Ngày (ngày/tháng/năm)').fill('2/1/2019');
  await expect(page.locator('#saved')).toHaveText('Chưa nhập.');
  // The fields follow the day until somebody types, and only a day with a number can be corrected.
  await expect(page.getByLabel('Cấp cứu (túi)')).toHaveValue('');
  await expect(page.getByLabel('Lý do sửa')).toBeHidden();
  await page.getByLabel('Ngày (ngày/tháng/năm)').fill('03/01/2019');
  await expect(page.getByLabel('Cấp cứu (túi)')).toHaveValue('7');
  await expect(page.getByLabel('Thường (túi)')).toHaveValue('20');
  await expect(page.getByLabel('Lý do sửa')).toBeVisible();
  await enter(page, '7', '20');
  await expect(page.getByText(/Không lưu thêm/)).toBeVisible();
  await enter(page, '7', '21');
  await expect(page.getByText(/hãy chọn lý do sửa/)).toBeVisible();
  await expect(rows).toHaveCount(2);
  await page.getByLabel('Lý do sửa').selectOption('typing');
  await enter(page, '7', '21');
  await expect(page.getByText(/^Đã lưu /)).toBeVisible();
  await page.reload();
  await expect(rows).toHaveCount(3);
  await expect(rows.nth(1).getByRole('cell')).toContainText(['lan', '03/01/2019', '27 (7 + 20)', '28 (7 + 21)', 'Nhập nhầm số', '04/01/2019']);
  await expect(rows.nth(2)).toContainText('27 (7 + 20)');
  await page.setViewportSize({ width: 375, height: 700 });
  for (const cell of await rows.nth(1).getByRole('cell').all()) {
    const box = await cell.boundingBox();
    expect(box!.x + box!.width).toBeLessThanOrEqual(375);
    expect(await cell.evaluate(e => getComputedStyle(e, '::before').whiteSpace)).toBe('normal'); // a long name wraps instead of covering the value
  }
  expect(await rows.nth(1).evaluate(row => row.scrollWidth <= row.clientWidth)).toBe(true);
  await page.getByLabel('Ngày (ngày/tháng/năm)').fill('02/01/2019');
  await rows.nth(2).getByRole('link', { name: '03/01/2019', exact: true }).click();
  await expect(page.getByLabel('Thường (túi)')).toHaveValue('21');
});

test('a refused entry still links to the missing days', async ({ page, desk }) => {
  await login(page, desk);
  await enter(page, '-1', '20');
  await expect(page.getByRole('alert')).toContainText('không được âm');
  await page.getByRole('link', { name: '02/01/2019', exact: true }).click();
  await expect(page.getByLabel('Ngày (ngày/tháng/năm)')).toHaveValue('02/01/2019');
  await expect(page.getByText('Chưa có lần nhập nào.')).toBeVisible();
});

test('a bad CSV row rolls back the batch, a corrected file overrides pasted text', async ({ page, desk }) => {
  await login(page, desk);
  const csv = 'ngay,cap_cuu,thuong,chua_biet,ly_do\n02/01/2019,6,22,,\n03/01/2019,-1,20,,';
  const save = page.getByRole('button', { name: 'Lưu tất cả' });
  await expect(page.getByLabel('Dán bảng CSV')).toBeHidden();
  await page.getByText('Nhập nhiều ngày cùng lúc').click();
  await page.getByLabel('Dán bảng CSV').fill(csv);
  await save.click();
  await expect(page.getByText('Chưa lưu dòng nào')).toBeInViewport();
  await expect(page.getByLabel('Dán bảng CSV')).toBeFocused();
  await page.getByLabel('Dán bảng CSV').fill(csv.replace('-1,20', '0,0'));
  await save.click();
  await expect(page.getByRole('checkbox')).toBeFocused();
  await expect(page.getByText('Cần xác nhận, chưa lưu')).toBeInViewport();
  await page.getByLabel('Dán bảng CSV').fill(csv);
  await expect(page.getByText('Chưa có lần nhập nào.')).toBeVisible();
  await expect(page.getByLabel('Dán bảng CSV')).toHaveValue(csv);
  await page.getByLabel(/Hoặc chọn tệp CSV/).setInputFiles({
    name: 'days.csv', mimeType: 'text/csv', buffer: Buffer.from('\uFEFF' + csv.replace('-1', '7')),
  });
  await expect(page.getByText('days.csv')).toBeVisible();
  await save.click();
  await expect(page.getByText(/^Đã lưu /)).toBeVisible();
  await page.reload();
  const rows = page.getByRole('row');
  await expect(rows).toHaveCount(3);
  await expect(rows.nth(1)).toContainText('27 (7 + 20)');
  await expect(rows.nth(2)).toContainText('28 (6 + 22)');
});

test('unknown stays missing, zero needs confirmation tied to the submitted values', async ({ page, desk }) => {
  await login(page, desk);
  const unreliable = page.locator('#reason option[value=unreliable]'), day = page.getByLabel('Ngày (ngày/tháng/năm)');
  await day.fill('01/01/2019');  // has a number, so it can be corrected
  await expect(unreliable).toBeDisabled();
  await page.getByLabel(/Chưa biết/).check();
  await expect(unreliable).toBeEnabled();
  await page.getByLabel('Lý do sửa').selectOption('unreliable');
  await page.getByLabel(/Đã có số/).check();
  await expect(page.getByLabel('Lý do sửa')).toHaveValue('');
  await day.fill('03/01/2019');
  await page.getByLabel(/Chưa biết/).check();
  await expect(page.getByLabel('Cấp cứu (túi)')).toBeDisabled();
  await page.getByRole('button', { name: 'Lưu', exact: true }).click();
  await expect(page.getByRole('cell', { name: /^(Số mới )?chưa biết$/ })).toBeVisible();
  await expect(page.getByLabel(/Chưa biết/)).toBeChecked();  // what was saved, not an empty form
  await page.getByRole('link', { name: '03/01/2019', exact: true }).first().click();
  await page.getByLabel(/Đã có số/).check();
  await enter(page, '0', '0');
  const confirm = page.getByRole('checkbox', { name: /Tôi đã kiểm tra lại/ });
  await confirm.check();
  await enter(page, '7', '20');
  await expect(page.getByText(/Số liệu đã đổi/)).toBeVisible();
  await expect(page.getByRole('row')).toHaveCount(2);
  await expect(confirm).not.toBeChecked();
  await enter(page, '0', '0');
  await confirm.check();
  await enter(page, '0', '0');
  await expect(page.getByText(/^Đã lưu /)).toBeVisible();
  await page.reload();
  await expect(page.locator('.card').first().getByRole('link', { name: '03/01/2019', exact: true })).toHaveCount(0);
  await expect(page.getByRole('row').nth(1)).toContainText('0 (0 + 0)');
  await expect(page.getByRole('row').nth(2)).toContainText('chưa biết');
});
