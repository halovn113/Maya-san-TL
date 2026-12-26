/**
 * ConsolePanel — the Director Console (control chatbot).
 *
 * Chat with the front-desk assistant to manage the project's knowledge by talking.
 * The assistant routes each message to a structured action that the backend executes;
 * mutating actions show an Undo button, destructive ones ask to confirm first.
 */

import { useState, useRef, useEffect, useCallback } from 'react'
import {
  consoleChat, consoleExecute, consoleUndo, getConsoleConfig, listSourceFiles, type SourceFileInfo,
  globalConsoleChat, globalConsoleExecute, globalConsoleUndo,
  type ProjectData, type ConsoleChatResponse,
} from '../services/api'
import { useI18n } from '../hooks/useI18n'
import { useAppStore } from '../stores/app'
import { Icons } from './Icons'

interface Props { project: ProjectData | null }

type Msg =
  | { kind: 'user'; text: string }
  | { kind: 'assistant'; text: string }
  | { kind: 'action'; text: string; actionId?: string; undone?: boolean }
  | { kind: 'error'; text: string }
  | { kind: 'confirm'; text: string; action: string; params: Record<string, unknown>; fileId?: string }

export default function ConsolePanel({ project }: Props) {
  const { t } = useI18n()
  const isGlobal = !project
  const [messages, setMessages] = useState<Msg[]>([{
    kind: 'assistant',
    text: t('assistant.intro'),
  }])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const scrollRef = useRef<HTMLDivElement>(null)
  const [files, setFiles] = useState<SourceFileInfo[]>([])
  const [fileId, setFileId] = useState(useAppStore.getState().activeFileId || '')
  const [connection, setConnection] = useState('')
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    if (project) {
      getConsoleConfig(project.id).then(config => { if (mounted.current) setConnection(`${config.is_local ? 'LOCAL' : 'API'} · ${config.provider} · ${config.model}`) }).catch(error => { if (mounted.current) setConnection(error.message) })
      listSourceFiles(project.id).then(result => { if (mounted.current) { setFiles(result); setFileId(current => result.some(file => file.name.split('_')[0] === current) ? current : '') } }).catch(() => {})
    }
    return () => { mounted.current = false }
  }, [project?.id])

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' })
  }, [messages])

  const push = useCallback((m: Msg) => { if (mounted.current) setMessages((prev) => [...prev, m]) }, [])

  const applyResponse = useCallback((r: ConsoleChatResponse, scopedFile?: string) => {
    if (r.reply) push({ kind: 'assistant', text: r.reply })
    if (r.needs_confirm && r.proposed) {
      push({ kind: 'confirm', text: `${scopedFile ? `@${files.find(file => file.name.split('_')[0] === scopedFile)?.name || scopedFile}\n` : ''}Xác nhận: ${r.proposed.action}?`, action: r.proposed.action, params: r.proposed.params, fileId: scopedFile })
    } else if (r.result) {
      if (!r.result.ok) push({ kind: 'error', text: r.result.message })
      else if (r.action !== 'ask_director')
        push({ kind: 'action', text: r.result.message, actionId: r.result.action_id })
    }
  }, [push, files])

  const send = useCallback(async () => {
    const text = input.trim()
    if (!text || busy) return
    setInput('')
    const selectedFile = files.find(file => file.name.split('_')[0] === fileId)
    push({ kind: 'user', text: selectedFile ? `@${selectedFile.name}\n${text}` : text })
    setBusy(true)
    try {
      const fn = isGlobal ? globalConsoleChat : (msg: string) => consoleChat(project!.id, msg, fileId || undefined)
      applyResponse(await fn(text), fileId || undefined)
    } catch (e) {
      push({ kind: 'error', text: (e as Error).message })
    } finally {
      setBusy(false)
    }
  }, [input, busy, isGlobal, project, push, applyResponse, fileId, files])

  const confirm = useCallback(async (action: string, params: Record<string, unknown>, idx: number, scopedFile?: string) => {
    setMessages((prev) => prev.filter((_, i) => i !== idx))
    setBusy(true)
    try {
      const fn = isGlobal ? globalConsoleExecute : (a: string, p: Record<string, unknown>) => consoleExecute(project!.id, a, p, scopedFile)
      const r: any = await fn(action, params)
      if (!r.result?.ok) push({ kind: 'error', text: r.result?.message })
      else push({ kind: 'action', text: r.result.message, actionId: r.result.action_id })
    } catch (e) {
      push({ kind: 'error', text: (e as Error).message })
    } finally {
      setBusy(false)
    }
  }, [isGlobal, project, push])

  const undo = useCallback(async (actionId: string) => {
    try {
      const fn = isGlobal ? globalConsoleUndo : (aid: string) => consoleUndo(project!.id, aid)
      const r: any = await fn(actionId)
      if (r.ok) {
        setMessages((prev) => prev.map((m) =>
          m.kind === 'action' && m.actionId === actionId ? { ...m, undone: true } : m))
        push({ kind: 'assistant', text: r.message })
      } else {
        push({ kind: 'error', text: r.message })
      }
    } catch (e) {
      push({ kind: 'error', text: (e as Error).message })
    }
  }, [isGlobal, project, push])

  return (
    <section className="flex-1 flex flex-col min-w-0 overflow-hidden">
      <div className="px-4 py-3 border-b border-line flex items-center gap-2">
        <Icons.MessageSquare size={15} className="text-accent shrink-0" />
        <h2 className="text-sm font-semibold text-ink">
          {t('assistant.title', 'AI Assistant')}{project ? ` — ${project.name}` : ` (${t('assistant.global', 'Global')})`}
        </h2>
        <span className="text-[10px] text-muted ml-auto">{t('assistant.subtitle', 'Manage glossary & story knowledge via chat')}</span>
      </div>

      {project && <div className="px-4 py-2 border-b border-line space-y-2 text-xs">
        <p className="text-muted">{connection || t('common.loading', 'Loading…')}</p>
        <label className="flex items-center gap-2"><span>{t('assistant.fileScope')}</span><select aria-label={t('assistant.fileScope')} disabled={busy} value={fileId} onChange={event => setFileId(event.target.value)} className="min-w-0 max-w-full bg-surface border border-line rounded px-2 py-1 text-ink"><option value="">{t('assistant.projectScope')}</option>{files.map(file => <option key={file.name} value={file.name.split('_')[0]}>@{file.name.replace(/^[^_]+_/, '')}</option>)}</select></label>
        <p className="text-muted">{t('assistant.scopeNote')}</p>
      </div>}
      <div ref={scrollRef} className="flex-1 overflow-y-auto px-4 py-3 space-y-3">
        {messages.map((m, i) => (
          <Bubble key={i} m={m} onConfirm={(a, p) => confirm(a, p, i, m.kind === 'confirm' ? m.fileId : undefined)} onUndo={undo} busy={busy} />
        ))}
      </div>

      <div className="border-t border-line p-3 flex gap-2">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }}
          placeholder={t('assistant.inputPlaceholder', 'Ask AI Assistant to inspect or update terms...')}
          disabled={busy}
          className="flex-1 min-w-0 bg-surface border border-line rounded-lg px-3 py-2 text-sm text-ink placeholder-muted focus:outline-none focus:border-accent"
        />
        <button
          onClick={send}
          disabled={busy || !input.trim()}
          className="px-4 py-2 bg-accent hover:bg-accent-hover disabled:opacity-40 text-white rounded-lg text-sm font-medium transition-colors"
        >
          {busy ? '…' : t('common.send', 'Send')}
        </button>
      </div>
    </section>
  )
}

function Bubble({ m, onConfirm, onUndo, busy }: {
  m: Msg
  onConfirm: (action: string, params: Record<string, unknown>) => void
  onUndo: (actionId: string) => void
  busy: boolean
}) {
  if (m.kind === 'user') {
    return (
      <div className="flex justify-end">
        <div className="max-w-[80%] bg-accent text-white rounded-2xl rounded-br-sm px-3 py-2 text-sm whitespace-pre-wrap">{m.text}</div>
      </div>
    )
  }
  if (m.kind === 'assistant') {
    return (
      <div className="flex justify-start">
        <div className="max-w-[80%] bg-surface-alt text-ink rounded-2xl rounded-bl-sm px-3 py-2 text-sm whitespace-pre-wrap">{m.text}</div>
      </div>
    )
  }
  if (m.kind === 'error') {
    return <div className="text-xs text-red-400 px-1">⚠ {m.text}</div>
  }
  if (m.kind === 'confirm') {
    return (
      <div className="flex justify-start">
        <div className="max-w-[85%] bg-amber-950/40 border border-amber-800/50 rounded-xl px-3 py-2 text-sm text-amber-200 space-y-2">
          <p>{m.text}</p>
          <div className="flex gap-2">
            <button onClick={() => onConfirm(m.action, m.params)} disabled={busy}
              className="px-3 py-1 bg-amber-600 hover:bg-amber-500 disabled:opacity-40 text-white rounded text-xs">Xác nhận</button>
          </div>
        </div>
      </div>
    )
  }
  // action card
  return (
    <div className="flex justify-start">
      <div className="max-w-[85%] bg-emerald-950/30 border border-emerald-800/40 rounded-xl px-3 py-2 text-sm text-emerald-200 flex items-center gap-3">
        <span className={m.undone ? 'line-through opacity-60' : ''}>✓ {m.text}</span>
        {m.actionId && !m.undone && (
          <button onClick={() => onUndo(m.actionId!)}
            className="ml-auto px-2 py-0.5 text-[11px] bg-surface-alt hover:bg-line border border-line rounded text-ink/80">↩ Hoàn tác</button>
        )}
        {m.undone && <span className="ml-auto text-[11px] text-muted">đã hoàn tác</span>}
      </div>
    </div>
  )
}
