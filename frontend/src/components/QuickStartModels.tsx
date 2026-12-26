/**
 * QuickStartModels — recommended small local models for offline testing.
 * Shows one-click install suggestions for Director + Translator roles.
 */

import { useState, useEffect } from 'react'
import { getLlamaCppStatus, installLlamaCpp, type LlamaCppStatus } from '../services/api'

interface Props {
  onSelectModel: (model: string, role: 'director' | 'translator') => void
}

interface RecommendedModel {
  id: string
  name: string
  size: string
  role: 'director' | 'translator' | 'both'
  description: string
  strengths: string
  ollamaCmd: string
  url: string
}

const RECOMMENDED_MODELS: RecommendedModel[] = [
  {
    id: 'qwen2.5:1.5b',
    name: 'Qwen 2.5 1.5B',
    size: '1.0 GB',
    role: 'director',
    description: 'Ultra-lightweight, fast analysis. Perfect for glossary & character extraction.',
    strengths: 'Fast inference, low RAM (~1.5GB), supports Chinese/Japanese/English',
    ollamaCmd: 'ollama pull qwen2.5:1.5b',
    url: 'https://ollama.com/library/qwen2.5:1.5b',
  },
  {
    id: 'qwen2.5:3b',
    name: 'Qwen 2.5 3B',
    size: '1.9 GB',
    role: 'both',
    description: 'Best all-around small model. Good for both Director analysis & translation.',
    strengths: 'Great multilingual, balanced speed/quality, best value for size',
    ollamaCmd: 'ollama pull qwen2.5:3b',
    url: 'https://ollama.com/library/qwen2.5:3b',
  },
  {
    id: 'phi3:3.8b',
    name: 'Phi-3 Mini 3.8B',
    size: '2.3 GB',
    role: 'director',
    description: 'Microsoft\'s efficient small model. Excellent reasoning for summaries.',
    strengths: 'Strong analytical reasoning, compact, English-optimized',
    ollamaCmd: 'ollama pull phi3:3.8b',
    url: 'https://ollama.com/library/phi3',
  },
  {
    id: 'llama3.2:3b',
    name: 'Llama 3.2 3B',
    size: '2.0 GB',
    role: 'both',
    description: 'Meta\'s efficient multilingual model. Good general-purpose choice.',
    strengths: 'Strong multilingual, good translation quality, well-rounded',
    ollamaCmd: 'ollama pull llama3.2:3b',
    url: 'https://ollama.com/library/llama3.2:3b',
  },
  {
    id: 'gemma2:2b',
    name: 'Gemma 2 2B',
    size: '1.6 GB',
    role: 'director',
    description: 'Google\'s efficient model. Surprising quality for its tiny size.',
    strengths: 'Very fast, extremely compact, good for quick analysis tasks',
    ollamaCmd: 'ollama pull gemma2:2b',
    url: 'https://ollama.com/library/gemma2:2b',
  },
  {
    id: 'qwen2.5:7b',
    name: 'Qwen 2.5 7B',
    size: '4.4 GB',
    role: 'translator',
    description: 'Excellent translation quality. Recommended for Translator role.',
    strengths: 'Top multilingual translation, handles nuance well, good for JP/CN→EN',
    ollamaCmd: 'ollama pull qwen2.5:7b',
    url: 'https://ollama.com/library/qwen2.5:7b',
  },
  {
    id: 'aya-expanse:8b',
    name: 'Aya Expanse 8B',
    size: '4.9 GB',
    role: 'translator',
    description: 'Purpose-built multilingual model. Strong translation across 23 languages.',
    strengths: 'Translation-optimized, 23 languages, high quality for its size',
    ollamaCmd: 'ollama pull aya-expanse:8b',
    url: 'https://ollama.com/library/aya-expanse:8b',
  },
  {
    id: 'llama3.1:8b',
    name: 'Llama 3.1 8B',
    size: '4.9 GB',
    role: 'translator',
    description: 'Meta\'s flagship medium model. Reliable translation quality.',
    strengths: 'Strong reasoning, good multilingual, widely tested',
    ollamaCmd: 'ollama pull llama3.1:8b',
    url: 'https://ollama.com/library/llama3.1:8b',
  },
  {
    id: 'gemma2:9b',
    name: 'Gemma 2 9B',
    size: '5.4 GB',
    role: 'translator',
    description: 'Google\'s efficient medium model. High quality per GB.',
    strengths: 'Excellent quality/size ratio, good for constrained environments',
    ollamaCmd: 'ollama pull gemma2:9b',
    url: 'https://ollama.com/library/gemma2:9b',
  },
]

const ROLE_COLORS: Record<string, string> = {
  director: 'border-accent/30 bg-accent/10 text-accent',
  translator: 'border-blue-700/50 bg-blue-900/20 text-blue-300',
  both: 'border-emerald-700/50 bg-emerald-900/20 text-emerald-300',
}

const ROLE_LABELS: Record<string, string> = {
  director: 'Director',
  translator: 'Translator',
  both: 'Both',
}

export default function QuickStartModels({ onSelectModel }: Props) {
  const [llamaStatus, setLlamaStatus] = useState<LlamaCppStatus | null>(null)
  const [installing, setInstalling] = useState<string | null>(null)
  const [message, setMessage] = useState('')

  useEffect(() => {
    getLlamaCppStatus().then(setLlamaStatus).catch(() => {})
  }, [])

  const directorModels = RECOMMENDED_MODELS.filter(m => m.role === 'director' || m.role === 'both')
  const translatorModels = RECOMMENDED_MODELS.filter(m => m.role === 'translator' || m.role === 'both')

  return (
    <div className="space-y-4">
      <div>
        <h4 className="text-xs font-medium text-muted uppercase tracking-wider mb-1">
          🧠 Recommended for Director AI <span className="text-muted/60 font-normal normal-case">(analysis, small & fast)</span>
        </h4>
        <div className="grid grid-cols-2 gap-2">
          {directorModels.map(m => (
            <ModelCard key={m.id} model={m} onSelect={() => onSelectModel(m.id, m.role === 'both' ? 'director' : m.role)} />
          ))}
        </div>
      </div>

      <div>
        <h4 className="text-xs font-medium text-muted uppercase tracking-wider mb-1">
          🌐 Recommended for Translator AI <span className="text-muted/60 font-normal normal-case">(quality, 3-9B)</span>
        </h4>
        <div className="grid grid-cols-2 gap-2">
          {translatorModels.map(m => (
            <ModelCard key={m.id} model={m} onSelect={() => onSelectModel(m.id, m.role === 'both' ? 'translator' : m.role)} />
          ))}
        </div>
      </div>
    </div>
  )
}

function ModelCard({ model, onSelect }: { model: RecommendedModel; onSelect: () => void }) {
  return (
    <div className={`p-2.5 rounded-lg border ${ROLE_COLORS[model.role]} hover:border-opacity-100 transition-colors cursor-pointer`}
      onClick={onSelect}>
      <div className="flex items-center justify-between mb-1">
        <span className="text-xs font-medium">{model.name}</span>
        <span className="text-[10px] opacity-60">{model.size}</span>
      </div>
      <p className="text-[10px] opacity-70 leading-relaxed mb-1.5">{model.description}</p>
      <div className="flex items-center justify-between">
        <span className="text-[10px] px-1.5 py-0.5 rounded bg-surface-alt/50">{ROLE_LABELS[model.role]}</span>
        <span className="text-[10px] opacity-50 font-mono">{model.ollamaCmd}</span>
      </div>
    </div>
  )
}

export { RECOMMENDED_MODELS }
