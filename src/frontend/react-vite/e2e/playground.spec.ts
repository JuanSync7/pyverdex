// title: Playground journey
// layer: frontend
// summary: Opens the built static showcase, goes from the overview to the Playground, and reads the sample report's verdict, dimension cards and function rows.
import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'

interface SampleReport {
  overall_status: string
  dimensions: { name: string }[]
  functions: { function_name: string }[]
}

// The journey reads its expectations from the same file the build bundles, so
// it follows the sample report instead of repeating its contents.
const sample = JSON.parse(
  readFileSync(new URL('../public/sample-report.json', import.meta.url), 'utf-8'),
) as SampleReport

test('a visitor reaches the Playground and reads the sample verdict', async ({ page }) => {
  expect(sample.dimensions.length).toBeGreaterThan(0)
  expect(sample.functions.length).toBeGreaterThan(0)

  await page.goto('/')
  await page.getByRole('link', { name: 'Playground' }).first().click()
  await expect(page.getByRole('heading', { level: 1, name: 'Playground' })).toBeVisible()

  const dashboard = page.locator('.playground-embed')
  await expect(dashboard.getByText('STATIC DEMO')).toBeVisible()
  await expect(dashboard.locator('.verdict')).toHaveText(sample.overall_status.toUpperCase())
  await expect(dashboard.locator('.card.dim')).toHaveCount(sample.dimensions.length)
  await expect(dashboard.locator('table.cov tbody tr')).toHaveCount(sample.functions.length)
  await expect(
    dashboard.locator('table.cov tbody tr').first().locator('td').nth(1),
  ).toHaveText(sample.functions[0].function_name)
})
