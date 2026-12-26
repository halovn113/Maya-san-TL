/**
 * QaReviewPanel — Post-translation QA findings list with filter pills,
 * click-to-jump chunk navigation, and 1-click single-line AI retranslation.
 */

import { useState } from 'react'
import { Icons } from './Icons'
import { MayaChan } from './Characters'
import type { QaIssue, QaIssueKind } from '../utils/translationQa'

interface QaReviewPanelProps {
  issues: QaIssue[]
  onClose: () => void
  onJumpToChunk: (chunkPos: number) => void
  onPreviewRetranslate: (issue: QaIssue) => Promise<string | null>
  onApplyRetranslate: (issue: QaIssue, nextText: string) => Promise<void>
  canRetranslate: boolean
}

const KIND_LABELS: Record<QaIssueKind, string> = {
  untranslated: 'Sót chữ gốc',
  placeholder: 'Thiếu mã game/sub',
  empty: 'Dòng trống',
  length: 'Độ dài lạ',
}

const KIND_STYLE: Record<QaIssueKind, string> = {
  untranslated: 'text-amber-500 bg-amber-500/10 border-amber-500/30',
  placeholder: 'text-red-400 bg-red-500/10 border-red-500/30',
  empty: 'text-red-400 bg-red-500/10 border-red-500/30',
  length: 'text-blue-400 bg-blue-500/10 border-blue-500/30',
}

export default function QaReviewPanel({
  issues,
  onClose,
  onJumpToChunk,
  onPreviewRetranslate,
  onApplyRetranslate,
  canRetranslate,
}: QaReviewPanelProps) {
  const [filter, setFilter] = useState<'all' | QaIssueKind>('all')
  const [busyId, setBusyId] = useState<string | null>(null)
  const [draftDiff, setDraftDiff] = useState<{ issue: QaIssue; nextText: string } | null>(null)

  const counts: Record<QaIssueKind, number> = {
    untranslated: 0,
    placeholder: 0,
    empty: 0,
    length: 0,
  }
  for (const iss of issues) counts[iss.kind]++

  const filtered = filter === 'all' ? issues : issues.filter((i) => i.kind === filter)

  return (
    <div className="mx-4 mt-2 p-3 bg-surface border border-line rounded-xl space-y-2.5 shadow-xs">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div className="flex items-center gap-2.5">
          <MayaChan size={36} mood={issues.length === 0 ? 'happy' : 'scold'} />
          <div>
            <div className="text-xs font-semibold text-ink">
              {issues.length === 0
                ? 'QA Soát lỗi: Sạch bong, không phát hiện lỗi!'
                : `QA Soát lỗi: Phát hiện ${issues.length} dòng nghi ngờ`}
            </div>
            <div className="text-[11px] text-muted">
              Quét tự động 0đ: sót chữ gốc, thiếu mã placeholder, dòng trống, độ dài bất thường.
            </div>
          </div>
        </div>
        <button
          onClick={onClose}
          className="p-1 rounded text-muted hover:text-ink hover:bg-surface-alt text-xs"
          aria-label="Close QA panel"
        >
          <Icons.X size={14} />
        </button>
      </div>

      {issues.length > 0 && (
        <>
          <div className="flex items-center gap-1.5 flex-wrap">
            <button
              onClick={() => setFilter('all')}
              className={`px-2 py-0.5 rounded-full text-[11px] border transition-colors ${
                filter === 'all'
                  ? 'bg-accent text-white border-accent'
                  : 'bg-surface-alt text-muted border-line hover:text-ink'
              }`}
            >
              Tất cả ({issues.length})
            </button>
            {(['placeholder', 'untranslated', 'empty', 'length'] as QaIssueKind[]).map((k) =>
              counts[k] > 0 ? (
                <button
                  key={k}
                  onClick={() => setFilter(k)}
                  className={`px-2 py-0.5 rounded-full text-[11px] border transition-colors ${
                    filter === k
                      ? 'bg-accent text-white border-accent'
                      : 'bg-surface-alt text-muted border-line hover:text-ink'
                  }`}
                >
                  {KIND_LABELS[k]} ({counts[k]})
                </button>
              ) : null,
            )}
          </div>

          <div className="max-h-56 overflow-y-auto divide-y divide-line/60 border border-line/70 rounded-lg bg-surface-alt/40">
            {filtered.slice(0, 60).map((iss) => (
              <div key={iss.id} className="p-2.5 flex items-start justify-between gap-3 text-xs">
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <button
                      onClick={() => onJumpToChunk(iss.chunkPos)}
                      className="px-1.5 py-0.5 rounded bg-surface border border-line hover:border-accent text-[10px] font-mono text-accent transition-colors"
                      title="Nhảy tới chunk này"
                    >
                      Chunk {iss.chunkPos + 1} · #{iss.itemIndex + 1}
                    </button>
                    <span className={`px-1.5 py-0.5 rounded border text-[10px] font-medium ${KIND_STYLE[iss.kind]}`}>
                      {KIND_LABELS[iss.kind]}
                    </span>
                    <span className="text-[11px] text-muted">{iss.detail}</span>
                  </div>
                  <div className="text-[11px] text-muted truncate" title={iss.source}>
                    <span className="font-medium text-ink/70">Gốc:</span> {iss.source}
                  </div>
                  {iss.translation && (
                    <div className="text-[11px] text-ink truncate" title={iss.translation}>
                      <span className="font-medium text-accent">Dịch:</span> {iss.translation}
                    </div>
                  )}
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  <button
                    onClick={() => onJumpToChunk(iss.chunkPos)}
                    className="px-2 py-1 rounded border border-line bg-surface hover:bg-surface-alt text-[11px] text-ink transition-colors"
                  >
                    Xem
                  </button>
                  <button
                    disabled={!canRetranslate || busyId === iss.id}
                    onClick={async () => {
                      setBusyId(iss.id)
                      try {
                        const candidate = await onPreviewRetranslate(iss)
                        if (candidate) setDraftDiff({ issue: iss, nextText: candidate })
                      } finally {
                        setBusyId(null)
                      }
                    }}
                    className="flex items-center gap-1 px-2 py-1 rounded bg-accent hover:bg-accent-hover text-white text-[11px] font-medium disabled:opacity-40 transition-colors"
                    title="Dịch thử lại dòng này & so sánh trước khi lưu"
                  >
                    {busyId === iss.id ? <Icons.Loader size={11} /> : <Icons.RefreshCw size={11} />}
                    Dịch lại
                  </button>
                </div>
              </div>
            ))}
            {filtered.length > 60 && (
              <div className="p-2 text-center text-[11px] text-muted">
                Đang hiển thị 60 / {filtered.length} dòng đầu tiên.
              </div>
            )}
          </div>
          {draftDiff && (
            <div className="p-2.5 rounded-lg border border-accent/40 bg-accent/5 space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-accent">
                  So sánh trước / sau (Chunk {draftDiff.issue.chunkPos + 1} · #{draftDiff.issue.itemIndex + 1})
                </span>
                <div className="flex items-center gap-1.5">
                  <button
                    onClick={() => setDraftDiff(null)}
                    className="px-2 py-0.5 rounded border border-line bg-surface text-muted hover:text-ink text-[11px]"
                  >
                    Giữ bản cũ
                  </button>
                  <button
                    onClick={async () => {
                      await onApplyRetranslate(draftDiff.issue, draftDiff.nextText)
                      setDraftDiff(null)
                    }}
                    className="px-2.5 py-0.5 rounded bg-emerald-600 hover:bg-emerald-500 text-white text-[11px] font-medium"
                  >
                    Áp dụng bản mới
                  </button>
                </div>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-[11px]">
                <div className="p-2 rounded bg-red-500/8 border border-red-500/20 text-ink/80">
                  <div className="text-[10px] font-semibold text-red-400 mb-0.5">Bản cũ</div>
                  {draftDiff.issue.translation || '(trống)'}
                </div>
                <div className="p-2 rounded bg-emerald-500/8 border border-emerald-500/25 text-ink">
                  <div className="text-[10px] font-semibold text-emerald-500 mb-0.5">Bản mới đề xuất</div>
                  {draftDiff.nextText}
                </div>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )
}
