import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
const browser = await chromium.launch(
  existsSync('/Applications/Google Chrome.app') ? { channel: 'chrome' } : {},
)
const page = await browser.newPage({ viewport: { width: 1440, height: 970 } })
const errors = []
page.on('pageerror', (e) => {
  errors.push(e.message)
  console.error(e.message)
})
const base = process.env.TEST_WEB || 'http://127.0.0.1:5173'
const next = (path) =>
  page
    .waitForResponse((r) => r.url().includes('/api/' + path) && r.ok(), {
      timeout: 60000,
    })
    .then((r) => r.json())
try {
  const pending = next('overview'),
    graph = next('graph')
  await page.goto(base)
  const d = await pending,
    g = await graph
  await page.waitForSelector('.network circle')
  await page.evaluate(() => document.fonts.ready)
  await page.screenshot({ path: '../.state/desktop.png', fullPage: true })
  const numbers = () =>
    page
      .locator('.value')
      .evaluateAll((els) =>
        els.map((el) => Number(el.textContent.replaceAll(',', ''))),
      )
  const first = await numbers()
  console.log(
    'Dashboard',
    first,
    'rendered nodes',
    g.vertices.length,
    'edges',
    g.links.length,
  )
  assert.equal(first[0], d.total)
  assert.equal(first[1], d.actors)
  assert.equal(first[3], d.retained)
  assert.equal(await page.locator('.network line').count(), g.links.length)
  assert.equal(await page.locator('.network circle').count(), g.vertices.length)
  const updated = await next('overview')
  await page.waitForFunction(
    (expected) =>
      document.querySelectorAll('.value')[3]?.textContent.replaceAll(',', '') ==
      expected,
    updated.retained,
  )
  assert.notEqual(updated.retained, d.retained)
  console.log('Dynamic update', updated.retained)
  await page.locator('button.rank').first().click()
  await page.waitForSelector('.selection')
  await page.getByLabel('Zoom in').click()
  await page.getByLabel('Fit graph').click()
  await page.getByLabel('Pause updates').click()
  await page.getByText(/Dashboard paused/).waitFor()
  await page.getByLabel('Resume updates').click()
  await page.locator('.status').click()
  assert.ok((await page.locator('.stage').count()) >= 5)
  await page.locator('.status').click()
  const term = await page
    .locator('button.topic')
    .first()
    .getAttribute('data-term')
  const topic = next('overview?window=1m&topic=')
  await page.locator('button.topic').first().click()
  const chosen = await topic
  assert.equal(chosen.topic, term)
  await page.locator('.chips button').click()
  await page.waitForSelector('option[value="en"]', { state: 'attached' })
  const lang = next('overview?window=1m&language=en')
  await page.getByLabel('Language').selectOption('en')
  assert.equal((await lang).language, 'en')
  const longer = next('overview?window=5m&language=en')
  await page.getByRole('button', { name: '5 min' }).click()
  assert.equal((await longer).seconds_per_point, 5)
  console.log('Graph, pause/resume, pipeline status and all filters verified')
  await page.setViewportSize({ width: 390, height: 844 })
  await page.waitForSelector('.plot')
  await page.waitForTimeout(400)
  await page.screenshot({ path: '../.state/mobile.png', fullPage: true })
  assert.ok(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  )
  await page.context().setOffline(true)
  await page
    .getByText(/Disconnected/)
    .first()
    .waitFor({ timeout: 18000 })
  await page.context().setOffline(false)
  console.log('Mobile layout and disconnected state verified', errors)
  assert.deepEqual(errors, [])
} finally {
  await browser.close()
}
