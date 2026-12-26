/**
 * ActivityFeed — real-time event log showing AI actions, imports, exports.
 * Feels like an IDE output panel at the bottom.
 */

import { useEffect, useRef, useState, useCallback } from 'react'
import { wsService } from '../services/websocket'
import { useI18n } from '../hooks/useI18n'

export interface ActivityEntry {
  id: string
  timestamp: string
  type: 'import' | 'analyze' | 'translate' | 'export' | 'memory' | 'system' | 'error'
  message: string
  detail?: string
}

interface ActivityFeedProps {
  entries: ActivityEntry[]
  onClear: () => void
  collapsed: boolean
  onToggle: () => void
}

const typeStyles: Record<string, string> = {
  import: 'text-emerald-400',
  analyze: 'text-accent',
  translate: 'text-blue-400',
  export: 'text-amber-400',
  memory: 'text-pink-400',
  system: 'text-muted',
  error: 'text-red-400',
}

const typeIcons: Record<string, string> = {
  import: '📥',
  analyze: '🧠',
  translate: '🌐',
  export: '📦',
  memory: '💾',
  system: '⚙',
  error: '❌',
}

export default function ActivityFeed({ entries, onClear, collapsed, onToggle }: ActivityFeedProps) {
  const { t } = useI18n()
  const bottomRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [entries.length])

  return (
    <div className={`border-t border-line bg-paper transition-all ${collapsed ? 'h-8' : 'h-40'}`}>
      {/* Header */}
      <div
        className="flex items-center justify-between px-4 py-1 border-b border-line cursor-pointer hover:bg-surface/50"
        onClick={onToggle}
      >
        <div className="flex items-center gap-2 text-[11px] text-muted">
          <span className={`transform transition-transform ${collapsed ? '-rotate-90' : ''}`}>
            ▼
          </span>
          <span>{t('activity.title', 'Nhật ký hoạt động')}</span>
          {!collapsed && entries.length > 0 && (
            <span className="text-muted/60">({entries.length})</span>
          )}
        </div>
        {!collapsed && (
          <button
            onClick={(e) => { e.stopPropagation(); onClear() }}
            className="text-[10px] text-muted/60 hover:text-muted"
          >
            {t('common.clear', 'Xóa')}
          </button>
        )}
      </div>

      {/* Entries */}
      {!collapsed && (
        <div className="overflow-y-auto h-[calc(100%-25px)] px-4 py-1 font-mono text-[11px] leading-relaxed">
          {entries.length === 0 ? (
            <div className="text-muted/60 py-2"></div>
          ) : (
            entries.map((entry) => (
              <div key={entry.id} className="flex gap-2 py-0.5 hover:bg-surface/30">
                <span className="text-muted/80 shrink-0 w-16">{entry.timestamp.slice(11, 19)}</span>
                <span className={typeStyles[entry.type] || 'text-muted'}>{typeIcons[entry.type] || '·'}</span>
                <span className="text-muted">{entry.message}</span>
                {entry.detail && (
                  <span className="text-muted/80 ml-1">{entry.detail}</span>
                )}
              </div>
            ))
          )}
          <div ref={bottomRef} />
        </div>
      )}
    </div>
  )
}

// Helper to add entries from anywhere
let _addEntry: ((entry: Omit<ActivityEntry, 'id' | 'timestamp'>) => void) | null = null

export function setActivityLogger(
  addFn: (entry: Omit<ActivityEntry, 'id' | 'timestamp'>) => void
) {
  _addEntry = addFn
}

export function logActivity(entry: Omit<ActivityEntry, 'id' | 'timestamp'>) {
  _addEntry?.(entry)
}
