/**
 * Zero-dependency E2E smoke test for NovelFlow AI (requires backend on :8000, optional Vite on :5173).
 * Run: npm run test:e2e
 */
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'

const API = process.env.API_BASE || 'http://localhost:8000/api'
const WEB = process.env.WEB_BASE || 'http://localhost:5173'

async function req(url, init) {
  const res = await fetch(url, init)
  const text = await res.text()
  let body = text
  try { body = JSON.parse(text) } catch {}
  return { status: res.status, ok: res.ok, body }
}

async function run() {
  let passed = 0
  const check = (name, fn) => async () => {
    await fn()
    passed++
    console.log(`[PASS] ${name}`)
  }

  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'novelflow-e2e-'))
  let projectId = ''
  let fileId = ''

  try {
    await check('Backend /api/health', async () => {
      const r = await req(`${API}/health`)
      assert.equal(r.status, 200)
      assert.equal(r.body.status, 'ok')
    })()

    await check('Instant translate endpoint', async () => {
      const r = await req(`${API}/instant-translate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: '林凡站在山巅。', source_lang: 'zh', target_lang: 'vi' }),
      })
      assert.equal(r.status, 200)
      assert.ok(typeof r.body.translation === 'string' && r.body.translation.length > 0)
    })()

    await check('Create project with ZH -> VI', async () => {
      const r = await req(`${API}/projects`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: 'E2E Smoke Project',
          root_path: tmpRoot,
          source_lang: 'zh',
          target_lang: 'vi',
          genre: ['wuxia'],
        }),
      })
      assert.equal(r.status, 201)
      assert.equal(r.body.source_lang, 'zh')
      assert.equal(r.body.target_lang, 'vi')
      projectId = r.body.id
    })()

    await check('Paste text & chunk', async () => {
      const r = await req(`${API}/projects/${projectId}/paste`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title: 'Chapter 1',
          text: '林凡站在山巅。\n\n远方云海翻涌。',
        }),
      })
      assert.equal(r.status, 200)
      assert.ok(r.body.file_id)
      fileId = r.body.file_id
    })()

    await check('Reader translated output returns 200 [] when untranslated', async () => {
      const r = await req(`${API}/projects/${projectId}/translated/${fileId}`)
      assert.equal(r.status, 200)
      assert.ok(Array.isArray(r.body))
    })()

    await check('Frontend HTML + SVG assets served (if Vite running)', async () => {
      try {
        const html = await req(WEB)
        assert.equal(html.status, 200)
        assert.ok(String(html.body).includes('Maya-san TL'))
        const logo = await req(`${WEB}/assets/maya-icon.png`)
        assert.equal(logo.status, 200)
      } catch (e) {
        if (String(e).includes('fetch failed')) {
          console.log('  (skipped Vite check — dev server not running)')
        } else {
          throw e
        }
      }
    })()
  } finally {
    if (projectId) {
      await req(`${API}/projects/${projectId}`, { method: 'DELETE' }).catch(() => {})
    }
    fs.rmSync(tmpRoot, { recursive: true, force: true })
  }

  console.log(`\nE2E Smoke: ${passed} checks passed.`)
}

run().catch((err) => {
  console.error('[FAIL]', err)
  process.exit(1)
})
