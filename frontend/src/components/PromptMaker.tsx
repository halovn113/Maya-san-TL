/**
 * PromptMaker — Rule builder for custom translation rules.
 *
 * Allows users to create/edit/delete rules with toggles (formality, honorific, prose)
 * and free-form custom instructions. Includes preview and AI-assisted drafting.
 */

import { useState, useEffect } from 'react'
import { listRules, createRule, updateRule, deleteRule, duplicateRule, previewRule, draftRule } from '../services/api'
import { getDesktopAdapter } from '../adapters/desktop'

interface Rule {
  id: string
  name: string
  custom_instructions: string
  toggles: {
    formality?: string
    honorific?: string
    prose?: string
    forbidden?: string[]
  }
  role: string
  scope: string
  created_at: string
  updated_at: string
}

interface Props {
  projectId: string
  show: boolean
  onClose: () => void
  onSelectRule?: (ruleId: string | null) => void
  activeRuleId?: string | null
  inline?: boolean
}



function emptyRule(): Partial<Rule> {
  return {
    name: '',
    custom_instructions: '',
    toggles: { formality: 'neutral', honorific: 'keep', prose: 'balanced', forbidden: [] },
    role: 'translator',
    scope: 'project',
  }
}

export default function PromptMaker({ projectId, show, onClose, onSelectRule, activeRuleId, inline = false }: Props) {
  const [rules, setRules] = useState<Rule[]>([])
  const [editing, setEditing] = useState<Partial<Rule> | null>(null)
  const [isNew, setIsNew] = useState(false)
  const [message, setMessage] = useState('')
  const [preview, setPreview] = useState<string | null>(null)
  const [draftDesc, setDraftDesc] = useState('')
  const [drafting, setDrafting] = useState(false)
  const [forbiddenInput, setForbiddenInput] = useState('')

  useEffect(() => {
    if (!show) return
    listRules(projectId).then(setRules).catch(e => setMessage(e.message))
  }, [show, projectId])

  const refresh = () => listRules(projectId).then(setRules).catch(() => {})

  const handleSave = async () => {
    if (!editing?.name) { setMessage('Name is required'); return }
    try {
      const payload = { ...editing }
      if (forbiddenInput.trim()) {
        payload.toggles = { ...payload.toggles, forbidden: forbiddenInput.split(',').map(s => s.trim()).filter(Boolean) }
      }
      if (isNew) {
        const created = await createRule(projectId, payload)
        setRules(prev => [...prev, created])
      } else if (editing.id) {
        const updated = await updateRule(projectId, editing.id, payload)
        setRules(prev => prev.map(r => r.id === updated.id ? updated : r))
      }
      setEditing(null)
      setIsNew(false)
      setMessage('Saved!')
    } catch (e: any) { setMessage(e.message) }
  }

  const handleDelete = async (ruleId: string) => {
    try {
      await deleteRule(projectId, ruleId)
      setRules(prev => prev.filter(r => r.id !== ruleId))
      if (editing?.id === ruleId) setEditing(null)
    } catch (e: any) { setMessage(e.message) }
  }

  const handleDuplicate = async (ruleId: string) => {
    try {
      const dup = await duplicateRule(projectId, ruleId)
      setRules(prev => [...prev, dup])
      setMessage('Duplicated!')
    } catch (e: any) { setMessage(e.message) }
  }

  const handlePreview = async (ruleId: string) => {
    try {
      const result = await previewRule(projectId, ruleId)
      setPreview(result.prompt)
    } catch (e: any) { setMessage(e.message) }
  }

  const handleDraft = async () => {
    if (!draftDesc.trim()) return
    setDrafting(true)
    try {
      const result = await draftRule(projectId, draftDesc)
      setEditing({ ...emptyRule(), ...result.draft })
      setIsNew(true)
      setMessage('Draft generated — review and save.')
    } catch (e: any) { setMessage(e.message) }
    finally { setDrafting(false) }
  }

  if (!show) return null

  const card = (
      <div className={inline ? 'bg-surface border border-line rounded-xl max-w-3xl mx-auto p-6 shadow-xs' : 'bg-surface border border-line rounded-xl w-[640px] max-h-[85vh] overflow-y-auto p-6 shadow-2xl'}>
        <div className="flex items-center justify-between mb-4">
          <div>
            <h2 className="text-lg font-display font-semibold text-ink">Style &amp; Translation Rules</h2>
            {inline && <p className="text-xs text-muted mt-0.5">Select an active rule profile to guide tone, honorifics, and custom instructions.</p>}
          </div>
          {!inline && <button onClick={onClose} className="text-muted hover:text-ink/80 text-xl">&times;</button>}
        </div>

        {/* Rule list */}
        {!editing && (
          <>
            <div className="space-y-2 mb-4">
              {rules.length === 0 && <p className="text-xs text-muted">No rules yet. Create one below.</p>}
              {rules.map(rule => (
                <div key={rule.id}
                  className={`p-3 rounded-lg border cursor-pointer transition-colors ${
                    activeRuleId === rule.id ? 'border-accent bg-accent/10' : 'border-line bg-surface-alt hover:border-accent/50'
                  }`}
                  onClick={() => onSelectRule?.(rule.id)}>
                  <div className="flex items-center justify-between">
                    <div>
                      <span className="text-sm font-medium text-ink">{rule.name}</span>
                      {activeRuleId === rule.id && <span className="ml-2 text-[10px] text-accent">ACTIVE</span>}
                      <p className="text-[10px] text-muted mt-0.5">
                        {rule.toggles?.formality !== 'neutral' ? `formality: ${rule.toggles?.formality}` : ''}
                        {rule.toggles?.prose !== 'balanced' ? ` · prose: ${rule.toggles?.prose}` : ''}
                        {rule.custom_instructions ? ` · has custom instructions` : ''}
                      </p>
                    </div>
                    <div className="flex gap-1" onClick={e => e.stopPropagation()}>
                      <button onClick={() => { setEditing(rule); setIsNew(false); setForbiddenInput((rule.toggles?.forbidden || []).join(', ')); }}
                        className="px-2 py-1 text-[10px] text-muted hover:text-ink border border-line rounded">Edit</button>
                      <button onClick={() => handlePreview(rule.id)}
                        className="px-2 py-1 text-[10px] text-muted hover:text-ink border border-line rounded">Preview</button>
                      <button onClick={() => handleDuplicate(rule.id)}
                        className="px-2 py-1 text-[10px] text-muted hover:text-ink border border-line rounded">Copy</button>
                      <button onClick={() => handleDelete(rule.id)}
                        className="px-2 py-1 text-[10px] text-red-400 hover:text-red-300 border border-line rounded">Del</button>
                    </div>
                  </div>
                </div>
              ))}
            </div>

            {/* AI Draft */}
            <div className="border-t border-line pt-3 mb-3">
              <label className="text-[10px] text-muted uppercase tracking-wider block mb-1">AI-assisted: describe your rule in natural language</label>
              <div className="flex gap-1">
                <input type="text" value={draftDesc} onChange={e => setDraftDesc(e.target.value)}
                  placeholder="e.g. Formal literary style, avoid slang, localize honorifics"
                  className="flex-1 bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent"
                  onKeyDown={e => e.key === 'Enter' && handleDraft()} />
                <button onClick={handleDraft} disabled={drafting}
                  className="px-3 py-1.5 text-xs bg-surface-alt hover:bg-line border border-line rounded disabled:opacity-50">
                  {drafting ? '...' : 'Draft'}
                </button>
              </div>
            </div>

            <button onClick={() => { setEditing(emptyRule()); setIsNew(true); setForbiddenInput(''); }}
              className="w-full py-2 text-sm bg-accent hover:bg-accent text-white rounded font-medium">
              + New Rule
            </button>
          </>
        )}

        {/* Rule editor */}
        {editing && (
          <div className="space-y-3">
            <div>
              <label className="block text-[10px] text-muted uppercase tracking-wider mb-1">Rule Name</label>
              <input type="text" value={editing.name || ''} onChange={e => setEditing((p: Partial<Rule> | null) => ({ ...p!, name: e.target.value }))}
                className="w-full bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-sm text-ink focus:outline-none focus:border-accent" />
            </div>

            {/* Toggles */}
            <div className="grid grid-cols-3 gap-3">
              <div>
                <label className="block text-[10px] text-muted mb-1">Formality</label>
                <select value={editing.toggles?.formality || 'neutral'}
                  onChange={e => setEditing((p: Partial<Rule> | null) => ({ ...p!, toggles: { ...p!.toggles, formality: e.target.value } }))}
                  className="w-full bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink">
                  <option value="casual">Casual</option>
                  <option value="neutral">Neutral</option>
                  <option value="formal">Formal</option>
                </select>
              </div>
              <div>
                <label className="block text-[10px] text-muted mb-1">Honorific</label>
                <select value={editing.toggles?.honorific || 'keep'}
                  onChange={e => setEditing((p: Partial<Rule> | null) => ({ ...p!, toggles: { ...p!.toggles, honorific: e.target.value } }))}
                  className="w-full bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink">
                  <option value="keep">Keep original</option>
                  <option value="localize">Localize</option>
                </select>
              </div>
              <div>
                <label className="block text-[10px] text-muted mb-1">Prose Style</label>
                <select value={editing.toggles?.prose || 'balanced'}
                  onChange={e => setEditing((p: Partial<Rule> | null) => ({ ...p!, toggles: { ...p!.toggles, prose: e.target.value } }))}
                  className="w-full bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink">
                  <option value="literal">Literal</option>
                  <option value="balanced">Balanced</option>
                  <option value="liberal">Liberal</option>
                </select>
              </div>
            </div>

            {/* Forbidden words */}
            <div>
              <label className="block text-[10px] text-muted mb-1">Forbidden Words (comma-separated)</label>
              <input type="text" value={forbiddenInput} onChange={e => setForbiddenInput(e.target.value)}
                placeholder="e.g. basically, literally, very"
                className="w-full bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink font-mono focus:outline-none focus:border-accent" />
            </div>

            {/* Custom instructions */}
            <div>
              <label className="block text-[10px] text-muted mb-1">Custom Instructions (free text)</label>
              <textarea value={editing.custom_instructions || ''}
                onChange={e => setEditing((p: Partial<Rule> | null) => ({ ...p!, custom_instructions: e.target.value }))}
                rows={4}
                placeholder="Additional translation instructions not covered by the toggles above..."
                className="w-full bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent resize-none" />
            </div>

            {/* Role */}
            <div>
              <label className="block text-[10px] text-muted mb-1">Apply to</label>
              <select value={editing.role || 'translator'}
                onChange={e => setEditing((p: Partial<Rule> | null) => ({ ...p!, role: e.target.value }))}
                className="w-full bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink">
                <option value="translator">Translator only</option>
                <option value="humanizer">Humanizer only</option>
                <option value="both">Both</option>
              </select>
            </div>

            {/* Actions */}
            <div className="flex gap-2">
              <button onClick={() => { setEditing(null); setIsNew(false); setPreview(null); }}
                className="px-3 py-2 text-sm bg-surface-alt hover:bg-line border border-line rounded text-ink/80">
                Cancel
              </button>
              <button onClick={handleSave}
                className="flex-1 py-2 text-sm bg-accent hover:bg-accent text-white rounded font-medium">
                {isNew ? 'Create Rule' : 'Save Changes'}
              </button>
            </div>
          </div>
        )}

        {/* Preview modal */}
        {preview && (
          <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-[60]" onClick={() => setPreview(null)}>
            <div className="bg-surface border border-line rounded-xl w-[560px] max-h-[80vh] p-5 shadow-2xl" onClick={e => e.stopPropagation()}>
              <div className="flex items-center justify-between mb-3">
                <h3 className="text-sm font-semibold text-ink">Final Prompt Preview</h3>
                <button onClick={() => setPreview(null)} className="text-muted hover:text-ink text-lg">&times;</button>
              </div>
              <pre className="text-[10px] text-ink/80 bg-surface-alt border border-line rounded-lg p-3 overflow-y-auto max-h-[60vh] whitespace-pre-wrap font-mono">
                {preview}
              </pre>
            </div>
          </div>
        )}

        {message && (
          <p className={`mt-2 text-xs ${message.includes('Saved') || message.includes('Duplicated') ? 'text-emerald-400' : 'text-red-400'}`}>
            {message}
          </p>
        )}
      </div>
  )

  if (inline) {
    return <div className="flex-1 overflow-y-auto p-6">{card}</div>
  }

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
      {card}
    </div>
  )
}
