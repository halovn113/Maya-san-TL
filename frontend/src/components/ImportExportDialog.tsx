/**
 * ImportExportDialog — modal popup with 4 grouped tabs (Sách, Phụ đề, Game, Tài liệu)
 * for import and export operations.
 */

import React, { useState, useCallback, useEffect } from 'react'
import { Icons } from './Icons'
import { useI18n } from '../hooks/useI18n'
import { readImportFile, getDesktopAdapter } from '../adapters/desktop'
import { previewBookStructure, type BookStructureOptions, type BookStructurePreview } from '../services/api'

interface FormatMeta {
  fmt: string
  ext: string
  label: string
}

interface GroupMeta {
  id: string
  labelKey: string
  icon: keyof typeof Icons
  formats: FormatMeta[]
  importExts: string[]
}

const GROUPS: GroupMeta[] = [
  {
    id: 'books', labelKey: 'importExport.tab.books', icon: 'Book',
    formats: [{ fmt: 'epub', ext: '.epub', label: 'EPUB' }, { fmt: 'docx', ext: '.docx', label: 'DOCX' }],
    importExts: ['epub', 'docx', 'pdf'],
  },
  {
    id: 'subs', labelKey: 'importExport.tab.subs', icon: 'Film',
    formats: [{ fmt: 'srt', ext: '.srt', label: 'SRT' }, { fmt: 'ass', ext: '.ass', label: 'ASS' }, { fmt: 'vtt', ext: '.vtt', label: 'VTT' }],
    importExts: ['srt', 'ass', 'ssa', 'vtt'],
  },
  {
    id: 'game', labelKey: 'importExport.tab.game', icon: 'Gamepad',
    formats: [
      { fmt: 'csv', ext: '.csv', label: 'CSV' },
      { fmt: 'json', ext: '.json', label: 'JSON' },
      { fmt: 'yaml', ext: '.yaml', label: 'YAML' },
      { fmt: 'xml', ext: '.xml', label: 'XML' },
      { fmt: 'ini', ext: '.ini', label: 'INI / Properties' },
      { fmt: 'rpy', ext: '.rpy', label: "Ren'Py (RPY)" },
      { fmt: 'po', ext: '.po', label: 'PO (gettext)' },
      { fmt: 'xlsx', ext: '.xlsx', label: 'Excel (XLSX)' },
      { fmt: 'ods', ext: '.ods', label: 'OpenDocument (ODS)' },
    ],
    importExts: ['csv', 'json', 'yaml', 'yml', 'xml', 'ini', 'properties', 'rpy', 'po', 'xlsx', 'ods'],
  },
  {
    id: 'docs', labelKey: 'importExport.tab.docs', icon: 'FileText',
    formats: [
      { fmt: 'txt', ext: '.txt', label: 'TXT' },
      { fmt: 'md', ext: '.md', label: 'Markdown' },
      { fmt: 'html', ext: '.html', label: 'HTML' },
      { fmt: 'rtf', ext: '.rtf', label: 'RTF' },
      { fmt: 'pptx', ext: '.pptx', label: 'PowerPoint (PPTX)' },
      { fmt: 'pdf', ext: '.pdf', label: 'PDF' },
    ],
    importExts: ['txt', 'md', 'html', 'htm', 'rtf', 'pptx', 'png', 'jpg', 'jpeg', 'webp', 'bmp'],
  },
]

function TabIcon({ icon, size }: { icon: keyof typeof Icons; size?: number }) {
  const IconComponent = Icons[icon]
  return <IconComponent size={size} />
}

interface Props {
  open: boolean
  onClose: () => void
  projectId: string
  activeFileId: string | null
  sourceFormat?: string
  translatedChunksSize: number
  onExport: (format: string, mode: string, preserveSource?: boolean, bookStructure?: BookStructureOptions, customFileName?: string) => Promise<void>
  onImportFile: (file: { name: string; content: string }) => Promise<void>
}

export function ImportExportDialog({ open, onClose, projectId, activeFileId, sourceFormat, translatedChunksSize, onExport, onImportFile }: Props) {
  const { t } = useI18n()
  const [activeTab, setActiveTab] = useState('books')
  const [exportMode, setExportMode] = useState<'translation_only' | 'bilingual'>('translation_only')
  const [preserveSource, setPreserveSource] = useState(true)
  const [exportingFmt, setExportingFmt] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [structured, setStructured] = useState(false)
  const [mapping, setMapping] = useState<BookStructurePreview | null>(null)
  const [mappingBusy, setMappingBusy] = useState(false)
  const [headings, setHeadings] = useState<string[]>([])
  const [titles, setTitles] = useState<Record<string, string>>({})
  const [omitRegions, setOmitRegions] = useState<string[]>([])
  const [defaultExportDir, setDefaultExportDir] = useState<string>(() => {
    try { return localStorage.getItem('maya-export-default-dir') || '' } catch { return '' }
  })
  const [askSaveDialog, setAskSaveDialog] = useState<boolean>(() => {
    try { return localStorage.getItem('maya-export-ask-save') === 'true' } catch { return false }
  })
  const [customFileName, setCustomFileName] = useState('')

  useEffect(() => {
    setStructured(false); setMapping(null); setHeadings([]); setTitles({}); setOmitRegions([])
  }, [open, projectId, activeFileId])
  useEffect(() => {
    if (!structured || !open || !activeFileId || preserveSource || exportMode !== 'translation_only') return
    let cancelled = false
    setMappingBusy(true); setError('')
    previewBookStructure(projectId, activeFileId).then(result => {
      if (!cancelled) { setMapping(result); setHeadings(result.headings.map(heading => heading.id)); setTitles({}); setOmitRegions([]) }
    }).catch(error => { if (!cancelled) { setError(error.message); setMapping(null) } }).finally(() => { if (!cancelled) setMappingBusy(false) })
    return () => { cancelled = true }
  }, [structured, open, activeFileId, projectId, preserveSource, exportMode])

  useEffect(() => {
    if (open) {
      setActiveTab(GROUPS.find(group => group.importExts.includes(sourceFormat || ''))?.id || 'books')
      setPreserveSource(true)
      setExportMode('translation_only')
      setError('')
    }
  }, [open, sourceFormat])

  useEffect(() => {
    if (!open) return
    const handler = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [open, onClose])

  const handleExport = useCallback(async (fmt: string) => {
    if (!activeFileId) return
    setExportingFmt(fmt)
    setError('')
    try {
      const options = structured && !preserveSource && exportMode === 'translation_only' && ['pdf', 'epub'].includes(fmt) && mapping
        ? { snapshot: mapping.snapshot, selected_heading_ids: headings, title_overrides: Object.fromEntries(Object.entries(titles).filter(([id]) => headings.includes(id))), omit_toc_region_ids: omitRegions } : undefined
      await onExport(fmt, exportMode, preserveSource, options, customFileName.trim() || undefined)
      onClose()
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Export failed')
    } finally {
      setExportingFmt(null)
    }
  }, [activeFileId, exportMode, preserveSource, onExport, onClose, structured, mapping, headings, titles, omitRegions, customFileName])

  const handleFileInput = useCallback(async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    e.target.value = ''
    try {
      await onImportFile(await readImportFile(file))
    } catch (error) {
      setError(error instanceof Error ? error.message : 'Import failed')
    }
  }, [onImportFile])

  if (!open) return null

  const currentGroup = GROUPS.find(g => g.id === activeTab) || GROUPS[0]
  const canExport = translatedChunksSize > 0 && !!activeFileId
  const showModePicker = true

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50" onClick={onClose}>
      <div
        className="bg-surface border border-line rounded-xl shadow-2xl w-full max-w-lg mx-4 max-h-[80vh] flex flex-col"
        onClick={e => e.stopPropagation()}
        onDragOver={e => { if (e.dataTransfer.types.includes('Files')) e.preventDefault() }}
        onDrop={async e => {
          if (!e.dataTransfer.types.includes('Files')) return
          e.preventDefault()
          e.stopPropagation()
          const failures: string[] = []
          for (const file of Array.from(e.dataTransfer.files)) {
            try {
              await onImportFile(await readImportFile(file))
            } catch (error) {
              failures.push(`${file.name}: ${error instanceof Error ? error.message : 'Import failed'}`)
            }
          }
          setError(failures.join('; '))
        }}
      >
        <div className="flex items-center justify-between px-5 py-4 border-b border-line">
          <h2 className="text-sm font-semibold text-ink">{t('importExport.title', 'Nhập & Xuất')}</h2>
          <button onClick={onClose} className="p-1 rounded hover:bg-line transition-colors">
            <Icons.X size={16} />
          </button>
        </div>

        <div className="flex border-b border-line px-2">
          {GROUPS.map(g => {
            const IconCmp = Icons[g.icon]
            return (
              <button
                key={g.id}
                onClick={() => {
                  setActiveTab(g.id)
                  if (g.id !== 'game' && g.id !== 'docs') setExportMode('translation_only')
                }}
                className={`flex items-center gap-1.5 px-3 py-2.5 text-xs font-medium border-b-2 transition-colors ${
                  activeTab === g.id ? 'border-amber-500 text-ink' : 'border-transparent text-muted hover:text-ink'
                }`}
              >
                <IconCmp size={14} />
                {t(g.labelKey, g.labelKey.replace('importExport.tab.', ''))}
              </button>
            )
          })}
        </div>

        <div className="flex-1 overflow-y-auto p-5">
          {error && (
            <div className="mb-3 px-3 py-2 rounded-lg bg-surface-alt border border-line text-xs text-red-400">{error}</div>
          )}

          {/* Default Export Folder & Filename Settings (1-click no-prompt export) */}
          {canExport && (
            <div className="mb-4 p-3 rounded-xl border border-line bg-surface-alt/50 space-y-2 text-xs">
              <div className="flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <span className="text-[11px] font-medium text-ink">
                    {t('export.defaultDirLabel', 'Thư mục xuất mặc định')}:{' '}
                  </span>
                  <span className="text-[11px] text-muted truncate block" title={defaultExportDir || '<project>/exports/'}>
                    {defaultExportDir || t('export.projectExportsFolder', '<Thư mục dự án>/exports/ (tự động)')}
                  </span>
                </div>
                <div className="flex items-center gap-1 shrink-0">
                  <button
                    type="button"
                    onClick={async () => {
                      const picked = await getDesktopAdapter().openFolderDialog()
                      if (picked) {
                        setDefaultExportDir(picked)
                        try { localStorage.setItem('maya-export-default-dir', picked) } catch { /* ignore */ }
                      }
                    }}
                    className="px-2 py-1 rounded-lg bg-surface border border-line text-[11px] text-muted hover:text-ink hover:border-accent/50 transition-colors"
                  >
                    {t('export.changeDir', 'Đổi thư mục')}
                  </button>
                  {defaultExportDir && (
                    <button
                      type="button"
                      onClick={() => {
                        setDefaultExportDir('')
                        try { localStorage.removeItem('maya-export-default-dir') } catch { /* ignore */ }
                      }}
                      className="px-2 py-1 rounded-lg bg-surface border border-line text-[11px] text-muted hover:text-ink transition-colors"
                      title="Quay lại thư mục exports mặc định của dự án"
                    >
                      ↺
                    </button>
                  )}
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  type="text"
                  value={customFileName}
                  onChange={(e) => setCustomFileName(e.target.value)}
                  placeholder={t('export.customNamePlaceholder', 'Tên file tùy chọn (để trống = tự đặt theo tên truyện)')}
                  className="flex-1 min-w-[200px] bg-surface border border-line rounded-lg px-2.5 py-1 text-[11px] text-ink placeholder-muted/60 focus:outline-none focus:border-accent"
                />
                <label className="inline-flex items-center gap-1.5 text-[11px] text-muted cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={askSaveDialog}
                    onChange={(e) => {
                      setAskSaveDialog(e.target.checked)
                      try { localStorage.setItem('maya-export-ask-save', e.target.checked ? 'true' : 'false') } catch { /* ignore */ }
                    }}
                    style={{ accentColor: 'var(--color-accent)' }}
                    className="w-3.5 h-3.5"
                  />
                  <span>{t('export.askWhereToSave', 'Hỏi nơi lưu mỗi lần')}</span>
                </label>
              </div>
            </div>
          )}

          {/* 1-Click Quick Export in Original Format */}
          {canExport && sourceFormat && (() => {
            const normFmt = ({ ssa: 'ass', htm: 'html', yml: 'yaml', properties: 'ini', png: 'txt', jpg: 'txt', jpeg: 'txt', webp: 'txt', bmp: 'txt' } as Record<string, string>)[sourceFormat.toLowerCase()] || sourceFormat.toLowerCase()
            const supported = GROUPS.some(g => g.formats.some(f => f.fmt === normFmt))
            if (!supported) return null
            return (
              <div className="mb-4 p-3 rounded-xl border border-amber-500/35 bg-amber-500/8 flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-xs font-semibold text-ink">
                    {t('importExport.quickOriginalTitle', 'Xuất nhanh đúng định dạng gốc')} (.{normFmt.toUpperCase()})
                  </div>
                  <div className="text-[11px] text-muted">
                    {t('importExport.quickOriginalDesc', 'Giữ đúng loại tệp đầu vào, không cần chọn thủ công trong các tab bên dưới.')}
                  </div>
                </div>
                <button
                  disabled={!!exportingFmt}
                  onClick={() => void handleExport(normFmt)}
                  className="shrink-0 flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-500 disabled:opacity-50 text-white text-xs font-medium transition-colors"
                >
                  {exportingFmt === normFmt ? <Icons.Loader size={13} className="animate-spin" /> : <Icons.Download size={13} />}
                  <span>.{normFmt.toUpperCase()}</span>
                </button>
              </div>
            )
          })()}

          {showModePicker && (
            <div className="mb-4 flex items-center gap-2">
              <span className="text-xs text-muted">{t('importExport.mode', 'Chế độ')}:</span>
              <button
                onClick={() => setExportMode('translation_only')}
                className={`px-2.5 py-1 rounded text-xs font-medium transition-colors ${
                  exportMode === 'translation_only' ? 'bg-amber-600 text-white' : 'bg-surface-alt text-muted hover:text-ink'
                }`}
              >
                {t('importExport.mode.translationOnly', 'Chỉ bản dịch')}
              </button>
              <button
                onClick={() => setExportMode('bilingual')}
                className={`px-2.5 py-1 rounded text-xs font-medium transition-colors ${
                  exportMode === 'bilingual' ? 'bg-amber-600 text-white' : 'bg-surface-alt text-muted hover:text-ink'
                }`}
              >
                {t('importExport.mode.bilingual', 'Song ngữ')}
              </button>
            </div>
          )}

          <div className="mb-5">
            <label className="block text-xs text-muted mb-2">{t('importExport.import', 'Nhập file')}</label>
            <div className="flex items-center gap-2">
              <label className="flex items-center gap-1.5 px-3 py-2 rounded-lg bg-amber-600 hover:bg-amber-500 text-white text-xs font-medium cursor-pointer transition-colors">
                <Icons.Upload size={12} />
                {t('importExport.import', 'Nhập file')}
                <input type="file" className="hidden" accept={currentGroup.importExts.map(e => `.${e}`).join(',')} onChange={handleFileInput} />
              </label>
              <span className="text-[10px] text-muted">{currentGroup.importExts.map(e => `.${e}`).join(', ')}</span>
            </div>
          </div>

          <div>
            <label className="flex gap-2 items-center text-xs text-ink mb-2">
              <input type="checkbox" checked={preserveSource} onChange={e => setPreserveSource(e.target.checked)} disabled={exportMode === 'bilingual'} />
              Giữ cấu trúc gốc — chỉ thay chữ ({sourceFormat?.toUpperCase() || 'cùng định dạng'})
            </label>
            <p className="text-xs text-muted mb-3">
              {exportMode === 'bilingual' || !preserveSource
                ? 'Dàn trang lại: có thể mất bảng, ảnh, màu và định dạng gốc.'
                : 'DOCX, EPUB, HTML, XLSX, ODS, TXT, SRT, ASS/SSA, VTT. PDF/RTF và import cũ chưa hỗ trợ bảo toàn. Chữ dài hơn có thể đổi ngắt dòng/phân trang.'}
            </p>
            {!preserveSource && exportMode === 'translation_only' && <div className="mb-3 space-y-2 text-xs">
              <label className="flex gap-2 items-center"><input type="checkbox" disabled={exportingFmt !== null} checked={structured} onChange={event => setStructured(event.target.checked)} />{t('bookStructure.enable')}</label>
              {structured && <p className="text-muted">{t('bookStructure.note')}</p>}
              {structured && mappingBusy && <p role="status">{t('common.loading', 'Loading…')}</p>}
              {structured && mapping && <div className="max-h-64 overflow-y-auto border border-line rounded p-2 space-y-3">
                <p>{t('bookStructure.headings')}: {mapping.headings.length}</p>
                {mapping.headings.map(heading => <div key={heading.id} className="space-y-1">
                  <label className="flex gap-2"><input type="checkbox" disabled={exportingFmt !== null} checked={headings.includes(heading.id)} onChange={event => setHeadings(previous => event.target.checked ? [...previous, heading.id] : previous.filter(id => id !== heading.id))} /><span>Chunk {heading.chunk_index + 1}, {heading.item_index + 1}: {heading.source_title}</span></label>
                  <input aria-label={`${t('bookStructure.exportTitle')}: ${heading.source_title}`} disabled={exportingFmt !== null || !headings.includes(heading.id)} className="w-full bg-surface border border-line rounded px-2 py-1" maxLength={240} value={titles[heading.id] ?? heading.target_title} onChange={event => setTitles(previous => ({ ...previous, [heading.id]: event.target.value }))} />
                </div>)}
                {mapping.toc_regions.map(region => <details key={region.id}><summary>{t('bookStructure.originalToc')} ({region.item_count})</summary><p className="whitespace-pre-wrap break-words">{region.excerpt}</p><label className="flex gap-2"><input type="checkbox" disabled={exportingFmt !== null} checked={omitRegions.includes(region.id)} onChange={event => setOmitRegions(previous => event.target.checked ? [...previous, region.id] : previous.filter(id => id !== region.id))} />{t('bookStructure.omit')}</label></details>)}
                {mapping.warnings.map((warning, index) => <p key={index} className="text-muted">{t(`bookStructure.warning.${warning.code}`, warning.code)} · {warning.item_id}</p>)}
              </div>}
            </div>}
            {preserveSource && <p className="text-xs text-muted mb-2">{t('bookStructure.preserveNote')}</p>}
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs text-muted">{t('importExport.export', 'Xuất file')}</span>
              {!canExport && (
                <span className="text-[10px] text-muted">
                  {!activeFileId
                    ? t('importExport.noFile', 'Chưa chọn file nguồn')
                    : t('importExport.noChunks', 'Chưa có đoạn dịch — chạy dịch trước')}
                </span>
              )}
            </div>
            <div className="grid grid-cols-2 gap-2">
              {currentGroup.formats.map(fmt => (
                <button
                  key={fmt.fmt}
                  onClick={() => canExport && handleExport(fmt.fmt)}
                  disabled={!canExport || exportingFmt !== null || (structured && !preserveSource && exportMode === 'translation_only' && ['pdf', 'epub'].includes(fmt.fmt) && (mappingBusy || !mapping || !headings.length)) || (preserveSource && exportMode === 'translation_only' && fmt.fmt !== (sourceFormat === 'ssa' ? 'ass' : sourceFormat === 'htm' ? 'html' : sourceFormat))}
                  className="flex items-center gap-2 px-3 py-2.5 rounded-lg border border-line hover:bg-surface-alt disabled:opacity-40 disabled:cursor-not-allowed text-xs text-ink transition-colors"
                >
                  {exportingFmt === fmt.fmt
                    ? <Icons.Loader size={12} className="animate-spin" />
                    : <Icons.File size={12} className="text-muted shrink-0" />}
                  <span className="truncate">{fmt.label}</span>
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="px-5 py-3 border-t border-line flex justify-end">
          <button onClick={onClose} className="px-4 py-1.5 rounded-lg bg-surface-alt hover:bg-line text-xs text-ink transition-colors">
            {t('common.close', 'Đóng')}
          </button>
        </div>
      </div>
    </div>
  )
}
