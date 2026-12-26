/**
 * GenreTagPicker — Searchable, scrollable multi-tag genre selector with
 * custom tag support and a helpful warning when no genre is tagged.
 */

import { useMemo, useState } from 'react'
import { useI18n } from '../hooks/useI18n'
import { Icons } from './Icons'

export interface GenreCatalogItem {
  id: string
  group: string
  vi: string
  en: string
}

const GROUP_LABELS: Record<string, { vi: string; en: string }> = {
  novel: { vi: 'Light Novel / Fantasy', en: 'Light Novel / Fantasy' },
  cjk: { vi: 'Cổ trang / Tu tiên / CJK', en: 'Wuxia / Xianxia / Historical' },
  modern: { vi: 'Hiện đại / Đời thường / Tâm lý', en: 'Modern / Romance / Drama' },
  scifi: { vi: 'Sci-Fi / Mecha / Quân sự', en: 'Sci-Fi / Mecha / Military' },
  media: { vi: 'Game / Visual Novel / Phụ đề', en: 'Game / VN / Subtitles' },
  docs: { vi: 'Tài liệu / Chuyên ngành', en: 'Non-Fiction / Technical' },
}

const GROUP_ORDER = ['novel', 'cjk', 'modern', 'scifi', 'media', 'docs']

interface GenreTagPickerProps {
  selected: string[]
  onChange: (next: string[]) => void
  catalog: GenreCatalogItem[]
  showUntaggedWarning?: boolean
  maxHeightClass?: string
}

function normalizeCustomTag(raw: string): string {
  return raw
    .trim()
    .toLowerCase()
    .replace(/\s+/g, '_')
    .replace(/[^a-z0-9_\-\u00c0-\u1ef9]/g, '')
}

export default function GenreTagPicker({
  selected,
  onChange,
  catalog,
  showUntaggedWarning = true,
  maxHeightClass = 'max-h-48',
}: GenreTagPickerProps) {
  const { t, lang } = useI18n()
  const [query, setQuery] = useState('')
  const isVi = lang === 'vi'

  const labelById = useMemo(() => {
    const map = new Map<string, string>()
    for (const item of catalog) {
      map.set(item.id, isVi ? item.vi : item.en)
    }
    return map
  }, [catalog, isVi])

  const filteredGroups = useMemo(() => {
    const q = query.trim().toLowerCase()
    const grouped: Record<string, GenreCatalogItem[]> = {}
    for (const item of catalog) {
      if (
        q &&
        !item.id.toLowerCase().includes(q) &&
        !item.vi.toLowerCase().includes(q) &&
        !item.en.toLowerCase().includes(q)
      ) {
        continue
      }
      if (!grouped[item.group]) grouped[item.group] = []
      grouped[item.group].push(item)
    }
    return GROUP_ORDER
      .filter((g) => grouped[g] && grouped[g].length > 0)
      .map((g) => ({
        id: g,
        label: isVi ? GROUP_LABELS[g]?.vi || g : GROUP_LABELS[g]?.en || g,
        items: grouped[g],
      }))
  }, [catalog, query, isVi])

  const toggle = (id: string) => {
    onChange(selected.includes(id) ? selected.filter((g) => g !== id) : [...selected, id])
  }

  const customCandidate = normalizeCustomTag(query)
  const canAddCustom =
    customCandidate.length >= 2 &&
    !selected.includes(customCandidate) &&
    !catalog.some((c) => c.id === customCandidate)

  const addCustom = () => {
    if (!canAddCustom) return
    onChange([...selected, customCandidate])
    setQuery('')
  }

  return (
    <div className="space-y-2">
      {/* Selected chips */}
      {selected.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {selected.map((id) => (
            <span
              key={id}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-accent/15 text-accent border border-accent/35"
            >
              <span>{labelById.get(id) || id.replace(/_/g, ' ')}</span>
              <button
                type="button"
                onClick={() => toggle(id)}
                className="hover:text-ink leading-none"
                aria-label={`Bỏ thẻ ${id}`}
              >
                ×
              </button>
            </span>
          ))}
        </div>
      )}

      {/* Warning when untagged */}
      {showUntaggedWarning && selected.length === 0 && (
        <div className="rounded-lg border border-amber-500/35 bg-amber-500/8 px-3 py-2 text-[11px] text-amber-600 dark:text-amber-300 flex items-start gap-2">
          <Icons.AlertTriangle size={13} className="shrink-0 mt-0.5" />
          <span>
            {t(
              'genre.untaggedWarning',
              'Chưa gắn thẻ thể loại — AI sẽ dùng chế độ trung tính. Gắn ít nhất 1 thẻ giúp đúng xưng hô, văn phong và tránh lệch ngữ cảnh hay tốn token thừa~',
            )}
          </span>
        </div>
      )}

      {/* Search + custom tag input */}
      <div className="flex items-center gap-1.5">
        <div className="relative flex-1">
          <Icons.Search size={12} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-muted/60" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && canAddCustom) {
                e.preventDefault()
                addCustom()
              }
            }}
            placeholder={t('genre.searchPlaceholder', 'Tìm thể loại hoặc gõ thẻ mới (vd: isekai, tu tiên, game)…')}
            className="w-full pl-7 pr-2.5 py-1.5 rounded-lg bg-surface-alt border border-line text-xs text-ink placeholder-muted/60 focus:outline-none focus:border-accent"
          />
        </div>
        {canAddCustom && (
          <button
            type="button"
            onClick={addCustom}
            className="px-2.5 py-1.5 rounded-lg bg-accent hover:bg-accent-hover text-white text-[11px] font-medium shrink-0 transition-colors"
          >
            + {t('genre.addCustom', 'Thêm thẻ')}
          </button>
        )}
      </div>

      {/* Scrollable categorized tag list */}
      <div className={`${maxHeightClass} overflow-y-auto rounded-lg border border-line bg-surface-alt/40 p-2.5 space-y-2.5`}>
        {filteredGroups.length === 0 ? (
          <div className="text-[11px] text-muted text-center py-3">
            {canAddCustom
              ? t('genre.pressEnterCustom', 'Không có sẵn — nhấn Enter hoặc bấm "+ Thêm thẻ" để tạo thẻ riêng.')
              : t('genre.noMatches', 'Không tìm thấy thể loại phù hợp.')}
          </div>
        ) : (
          filteredGroups.map((group) => (
            <div key={group.id}>
              <div className="text-[10px] font-semibold uppercase tracking-wider text-muted/70 mb-1.5">
                {group.label}
              </div>
              <div className="flex flex-wrap gap-1.5">
                {group.items.map((item) => {
                  const active = selected.includes(item.id)
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => toggle(item.id)}
                      className={`px-2 py-1 rounded-lg text-[11px] border transition-all ${
                        active
                          ? 'bg-accent text-white border-accent font-medium shadow-xs'
                          : 'bg-surface border-line text-muted hover:text-ink hover:border-accent/40'
                      }`}
                    >
                      {isVi ? item.vi : item.en}
                    </button>
                  )
                })}
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  )
}
