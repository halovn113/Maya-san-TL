/**
 * translationQa — Code-only ETA/duration estimator + post-translation QA scanner.
 *
 * Flags untranslated CJK leftovers, missing game/sub placeholders, empty lines,
 * and extreme length anomalies without spending any AI tokens.
 */

import type { ChunkData, ChunkItem } from '../services/api'

export type QaIssueKind = 'untranslated' | 'placeholder' | 'empty' | 'length'

export interface QaIssue {
  id: string
  chunkIndex: number
  chunkPos: number // 0-based index in chunks[]
  itemIndex: number
  kind: QaIssueKind
  source: string
  translation: string
  detail: string
}

const CJK_RE = /[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]/
const PLACEHOLDER_RE =
  /(?:\{\\[^}]+\}|\{[a-zA-Z0-9_.:-]*\}|%[0-9$]*[sdif]|\\[NCVIGP]\[\d+\]|\\[nrt]|<\/?[a-zA-Z][a-zA-Z0-9_=-]*(?:[#"'.:=a-zA-Z0-9_-]*)>)/g

export function formatDuration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds))
  if (s < 60) return `${s}s`
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const rem = s % 60
  if (h > 0) return `${h}h${String(m).padStart(2, '0')}m`
  return `${m}m${String(rem).padStart(2, '0')}s`
}

export function estimateModeSeconds(
  numChunks: number,
  mode: 'instant' | 'fast' | 'ai',
  enableHumanize = false,
): number {
  if (numChunks <= 0) return 0
  if (mode === 'instant') return Math.max(1, Math.round(numChunks * 0.25))
  if (mode === 'fast') return Math.max(2, Math.round(numChunks * 2.2))
  const perChunk = enableHumanize ? 4.8 : 3.4
  const bootstrapSec = numChunks >= 3 ? 7 : 3
  return Math.max(4, Math.round(bootstrapSec + numChunks * perChunk))
}

export function computeLiveEta(
  done: number,
  total: number,
  runElapsedSec: number,
  runDoneDelta: number,
): { etaSec: number | null; secPerChunk: number | null } {
  if (total <= 0 || done >= total || runDoneDelta <= 0 || runElapsedSec <= 0) {
    return { etaSec: null, secPerChunk: null }
  }
  const secPerChunk = runElapsedSec / runDoneDelta
  const remaining = Math.max(0, total - done)
  return {
    etaSec: Math.round(remaining * secPerChunk),
    secPerChunk: Number(secPerChunk.toFixed(1)),
  }
}

function extractPlaceholders(text: string): string[] {
  const matches = text.match(PLACEHOLDER_RE)
  return matches ? Array.from(new Set(matches)) : []
}

export function scanTranslationQa(
  chunks: ChunkData[],
  translatedChunks: Map<number, ChunkItem[]>,
  targetLang: string,
): QaIssue[] {
  const issues: QaIssue[] = []
  const checkCjk = targetLang === 'vi' || targetLang === 'en'

  chunks.forEach((chunk, chunkPos) => {
    const tItems = translatedChunks.get(chunk.chunk_index)
    if (!tItems || tItems.length === 0) return

    chunk.items.forEach((srcItem, itemIndex) => {
      const src = (srcItem.text || '').trim()
      if (!src) return
      const tr = (tItems[itemIndex]?.translation || '').trim()
      const baseId = `${chunk.chunk_index}:${itemIndex}`

      // 1. Empty translation
      if (!tr) {
        issues.push({
          id: `${baseId}:empty`,
          chunkIndex: chunk.chunk_index,
          chunkPos,
          itemIndex,
          kind: 'empty',
          source: src,
          translation: '',
          detail: 'Chưa có bản dịch (trống)',
        })
        return
      }

      // 2. Missing game/sub code placeholders
      const srcPh = extractPlaceholders(src)
      if (srcPh.length > 0) {
        const missing = srcPh.filter((p) => !tr.includes(p))
        if (missing.length > 0) {
          issues.push({
            id: `${baseId}:placeholder`,
            chunkIndex: chunk.chunk_index,
            chunkPos,
            itemIndex,
            kind: 'placeholder',
            source: src,
            translation: tr,
            detail: `Thiếu mã gốc: ${missing.slice(0, 3).join(', ')}`,
          })
        }
      }

      // 3. Untranslated CJK/Kana/Hangul in VI/EN output
      if (checkCjk && CJK_RE.test(tr)) {
        issues.push({
          id: `${baseId}:untranslated`,
          chunkIndex: chunk.chunk_index,
          chunkPos,
          itemIndex,
          kind: 'untranslated',
          source: src,
          translation: tr,
          detail: 'Còn sót ký tự gốc (CJK/Kana/Hangul)',
        })
      }

      // 4. Extreme length anomaly (skip short lines & CJK-to-Latin natural expansion)
      if (src.length >= 35) {
        const ratio = tr.length / src.length
        const isCjkSrc = CJK_RE.test(src)
        const minRatio = isCjkSrc ? 0.5 : 0.25
        const maxRatio = isCjkSrc ? 5.5 : 3.2
        if (ratio < minRatio || ratio > maxRatio) {
          issues.push({
            id: `${baseId}:length`,
            chunkIndex: chunk.chunk_index,
            chunkPos,
            itemIndex,
            kind: 'length',
            source: src,
            translation: tr,
            detail:
              ratio < minRatio
                ? `Bản dịch quá ngắn (${tr.length}/${src.length} ký tự)`
                : `Bản dịch quá dài (${tr.length}/${src.length} ký tự)`,
          })
        }
      }
    })
  })

  return issues
}
