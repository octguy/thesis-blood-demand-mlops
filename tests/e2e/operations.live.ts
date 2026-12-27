import { expect, test } from '@playwright/test';

test('the public operations dashboard renders a pipeline status through nginx', async ({ page }) => {
  await page.goto('/van-hanh');
  const dashboard = page.frameLocator('iframe[title="Vận hành"]');
  const pipeline = dashboard.getByRole('region').filter({
    has: dashboard.getByRole('heading', { name: 'Pipeline', exact: true }),
  });
  await expect(pipeline.getByText(/^(ok|running|interrupted|failed|no night yet)$/)).toBeVisible({ timeout: 30_000 });
  await expect(dashboard.getByText('Failed to load dashboard')).toHaveCount(0);
});
