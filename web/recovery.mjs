// Controlled interruption of this project's collector only.
import { chromium } from 'playwright'
import { execFileSync } from 'node:child_process'
import assert from 'node:assert/strict'
const pid = Number(process.env.COLLECTOR_PID)
assert.ok(
  pid > 1 &&
    execFileSync('ps', ['-o', 'args=', '-p', String(pid)])
      .toString()
      .trim()
      .endsWith('-m pulse.stream'),
)
const browser = await chromium.launch({ channel: 'chrome' })
const page = await browser.newPage()
try {
  await page.goto('http://127.0.0.1:5173')
  await page.waitForSelector('.status.live', { timeout: 60000 })
  await page.waitForSelector('.plot')
  console.log('Live before interruption', new Date())
  process.kill(pid, 'SIGSTOP')
  try {
    await page
      .getByText('Disconnected · Displayed data may be stale')
      .waitFor({ timeout: 36000 })
    console.log('Stale warning visible', new Date())
  } finally {
    process.kill(pid, 'SIGCONT')
  }
  await page.waitForSelector('.status.live', { timeout: 90000 })
  console.log('Live after recovery', new Date())
} finally {
  await browser.close()
}
