/** Edits each item separately so paragraph boundaries remain stable. */
import { useEffect, useRef } from 'react'

interface ChunkPageEditorProps {
  items: { text: string; translation?: string }[]
  chunkIndex: number
  translated?: boolean
  readOnly?: boolean
  onEdit: (chunkIndex: number, itemIndex: number, value: string) => void
}

function Paragraph({ value, readOnly, onChange }: { value: string; readOnly: boolean; onChange: (value: string) => void }) {
  const ref = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    if (ref.current) {
      ref.current.style.height = 'auto'
      ref.current.style.height = `${ref.current.scrollHeight}px`
    }
  }, [value])

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (readOnly || !(e.ctrlKey || e.metaKey)) return
    const key = e.key.toLowerCase()
    if (key !== 'i' && key !== 'b') return
    const el = ref.current
    if (!el) return
    e.preventDefault()
    const start = el.selectionStart ?? 0
    const end = el.selectionEnd ?? 0
    const marker = key === 'b' ? '**' : '*'
    const selected = value.slice(start, end)
    const next = value.slice(0, start) + marker + selected + marker + value.slice(end)
    onChange(next)
    requestAnimationFrame(() => {
      if (!ref.current) return
      ref.current.focus()
      if (selected.length > 0) {
        ref.current.setSelectionRange(start + marker.length, end + marker.length)
      } else {
        ref.current.setSelectionRange(start + marker.length, start + marker.length)
      }
    })
  }

  return <textarea ref={ref} value={value} readOnly={readOnly} onChange={e => onChange(e.target.value)} onKeyDown={handleKeyDown}
    aria-label={readOnly ? 'Source paragraph' : 'Edit paragraph'} rows={1} dir="auto" spellCheck={false}
    className="block w-full px-2 md:px-4 text-sm md:text-base bg-transparent text-ink font-serif resize-none overflow-hidden focus:outline-none focus:ring-1 focus:ring-accent/50 rounded"
    style={{ fontFamily: 'var(--font-serif)', lineHeight: '1.9' }} />
}

export default function ChunkPageEditor({ items, chunkIndex, translated = false, readOnly = false, onEdit }: ChunkPageEditorProps) {
  return <div className="w-full max-w-3xl mx-auto space-y-4">
    {items.map((item, index) => <Paragraph key={index} value={(translated ? (item.translation ?? item.text) : item.text).normalize('NFC')}
      readOnly={readOnly} onChange={value => onEdit(chunkIndex, index, value)} />)}
    <div className="text-right px-2 text-[10px] text-muted/50">{items.length} paragraphs</div>
  </div>
}
