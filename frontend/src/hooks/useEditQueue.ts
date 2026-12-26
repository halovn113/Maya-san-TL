import { useSyncExternalStore } from 'react'
import { updateChunkItems, type ChunkItemUpdate } from '../services/api'

type Entry = { projectId: string; fileId: string; edit: ChunkItemUpdate }
type Status = 'saved' | 'pending' | 'error' | 'storage-error'
const KEY = 'novelflow-pending-edits-v1'
let queue: Entry[] = []
let status: Status = 'saved'
let timer: ReturnType<typeof setTimeout> | undefined
let running = false
let initialized = false
let invalidStoredQueue = false
const listeners = new Set<() => void>()
let snapshot: { status: Status; count: number } = { status, count: 0 }
function publish(next: Status) {
  status = next
  snapshot = { status, count: queue.length }
  listeners.forEach(fn => fn())
}
function persist(): boolean {
  if (invalidStoredQueue) return false
  try {
    if (queue.length) localStorage.setItem(KEY, JSON.stringify(queue))
    else localStorage.removeItem(KEY)
    return true
  } catch { return false }
}
function initialize() {
  if (initialized) return
  initialized = true
  try {
    const raw = localStorage.getItem(KEY)
    if (raw) {
      const stored: unknown = JSON.parse(raw)
      if (!Array.isArray(stored) || !stored.every(e => e && typeof e.projectId === 'string' && typeof e.fileId === 'string' && e.edit && Number.isInteger(e.edit.chunk_index) && Number.isInteger(e.edit.item_index))) throw new Error('Invalid saved edit queue')
      queue = stored
    }
    publish(queue.length ? 'pending' : 'saved')
    if (queue.length) void flush()
  } catch { invalidStoredQueue = true; publish('storage-error') }
  window.addEventListener('beforeunload', e => {
    if (!queue.length && status !== 'storage-error') return
    e.preventDefault()
    e.returnValue = ''
  })
  window.addEventListener('online', () => { if (queue.length) void flush() })
}
async function flush() {
  if (timer) clearTimeout(timer)
  timer = undefined
  if (running) return
  if (!queue.length) { if (persist()) publish('saved'); else publish('storage-error'); return }
  running = true
  publish('pending')
  while (queue.length) {
    const entry = queue[0]
    try { await updateChunkItems(entry.projectId, entry.fileId, [entry.edit]) }
    catch { running = false; publish('error'); return }
    queue.shift()
    if (!persist()) { running = false; publish('storage-error'); return }
  }
  running = false
  publish('saved')
}
function enqueue(projectId: string, fileId: string | null, edit: ChunkItemUpdate) {
  initialize()
  if (!fileId) return
  const start = running ? 1 : 0
  const index = queue.findIndex((e, i) => i >= start && e.projectId === projectId && e.fileId === fileId &&
    e.edit.chunk_index === edit.chunk_index && e.edit.item_index === edit.item_index && ('text' in e.edit) === ('text' in edit))
  if (index >= 0) queue[index] = { projectId, fileId, edit }
  else queue.push({ projectId, fileId, edit })
  const durable = persist()
  publish(durable ? 'pending' : 'storage-error')
  if (timer) clearTimeout(timer)
  timer = setTimeout(() => void flush(), 800)
}
function subscribe(listener: () => void) {
  listeners.add(listener)
  initialize()
  return () => { listeners.delete(listener) }
}
export function useEditQueue() {
  const state = useSyncExternalStore(subscribe, () => snapshot)
  return { ...state, enqueue, retry: flush }
}

/** Apply unsaved edits to freshly loaded data, preserving drafts across navigation. */
export function applyPendingEdits(projectId: string, fileId: string, chunks: any[], translated: boolean) {
  initialize()
  for (const { projectId: pid, fileId: fid, edit } of queue) {
    if (pid !== projectId || fid !== fileId) continue
    const chunk = chunks.find(c => c.chunk_index === edit.chunk_index)
    const item = chunk?.items?.[edit.item_index]
    if (!item) continue
    if (translated && edit.translation !== undefined) item.translation = edit.translation
    if (!translated && edit.text !== undefined) item.text = edit.text
  }
  return chunks
}

