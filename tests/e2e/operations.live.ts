import { expect, test } from '@playwright/test';

test('the public operations dashboard renders a pipeline status through nginx', async ({ page }) => {
  await page.goto('/van-hanh');
  const dashboard = page.frameLocator('iframe[title="Vận hành"]');
  const pipeline = dashboard.getByRole('region').filter({
    has: dashboard.getByRole('heading', { name: 'Pipeline · latest' }),
  });
  await expect(pipeline.getByText(/^(finished|late|failed|on time|unknown)$/)).toBeVisible({ timeout: 30_000 });
  await expect(dashboard.getByText('Failed to load dashboard')).toHaveCount(0);
});
