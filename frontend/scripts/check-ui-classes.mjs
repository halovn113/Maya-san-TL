/**
 * check-ui-classes.mjs — advisory guard against raw gray/slate classes.
 *
 * Fails when new raw Tailwind gray/slate classes appear in product
 * components. Currently advisory: run with `npm run check:ui` and check
 * the remaining count. Do not wire into CI until count is 0.
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../src/')
const banned = [/bg-gray-/, /text-gray-/, /border-gray-/, /bg-slate-/, /text-slate-/, /border-slate-/]
const allowedFiles = new Set(['Icons.tsx'])

function walk(dir) {
  const out = []
  for (const name of fs.readdirSync(dir)) {
    const p = path.join(dir, name)
    const st = fs.statSync(p)
    if (st.isDirectory()) out.push(...walk(p))
    else if (/\.tsx?$/.test(name)) out.push(p)
  }
  return out
}

let failed = false
const hits = []
for (const file of walk(ROOT)) {
  if (allowedFiles.has(path.basename(file))) continue
  const text = fs.readFileSync(file, 'utf8')
  for (const re of banned) {
    if (re.test(text)) {
      const rel = path.relative(ROOT, file)
      hits.push(`${re} in ${rel}`)
      failed = true
    }
  }
}

if (hits.length > 0) {
  console.error(`[check:ui] ${hits.length} banned raw color class(es) found:`)
  for (const h of hits.slice(0, 40)) console.error(`  ${h}`)
  if (hits.length > 40) console.error(`  … and ${hits.length - 40} more`)
} else {
  console.log('[check:ui] OK — no banned raw gray/slate classes.')
}
process.exit(failed ? 1 : 0)
