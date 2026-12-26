/**
 * ConnectionTestPanel — Test connection + Test translate buttons.
 * Test translate sends one fixed sentence to the selected provider.
 * Never logs or returns the API key.
 */
import { useState } from 'react'
import { useI18n } from '../../hooks/useI18n'
import { testAiConfig, testAiTranslate } from '../../services/api'

interface ConnectionTestPanelProps {
  buildPayload: () => Record<string, unknown>
}

export function ConnectionTestPanel({ buildPayload }: ConnectionTestPanelProps) {
  const { t } = useI18n()
  const [testingConn, setTestingConn] = useState(false)
  const [testingTranslate, setTestingTranslate] = useState(false)
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null)

  const handleTestConnection = async () => {
    setTestingConn(true)
    setResult(null)
    try {
      const r = await testAiConfig(buildPayload())
      setResult({ ok: r.connected, text: r.connected ? `Connected (${r.provider}/${r.model})` : 'Not connected' })
    } catch (e: any) {
      setResult({ ok: false, text: e.message || 'Connection test failed' })
    } finally {
      setTestingConn(false)
    }
  }

  const handleTestTranslate = async () => {
    setTestingTranslate(true)
    setResult(null)
    try {
      const r = await testAiTranslate({
        config: buildPayload(),
        text: 'Hello, how are you today?',
        source_lang: 'en',
        target_lang: 'vi',
      })
      setResult({ ok: r.ok, text: r.ok ? r.output : (r.error || 'Translate test failed') })
    } catch (e: any) {
      setResult({ ok: false, text: e.message || 'Translate test failed' })
    } finally {
      setTestingTranslate(false)
    }
  }

  return (
    <div className="rounded-lg border border-line bg-surface-alt/40 p-3">
      <h4 className="text-[10px] text-muted uppercase tracking-wider mb-2">
        {t('modelManager.connectionTest', 'Connection test')}
      </h4>
      <div className="flex gap-2">
        <button
          onClick={handleTestConnection}
          disabled={testingConn || testingTranslate}
          className="px-3 py-1.5 text-xs bg-surface-alt hover:bg-line disabled:opacity-50 border border-line rounded text-ink/80 transition-colors"
        >
          {testingConn ? '...' : t('modelManager.testConnection', 'Test connection')}
        </button>
        <button
          onClick={handleTestTranslate}
          disabled={testingConn || testingTranslate}
          className="px-3 py-1.5 text-xs bg-accent/10 hover:bg-accent/20 disabled:opacity-50 border border-accent/40 rounded text-accent transition-colors"
        >
          {testingTranslate ? '...' : t('modelManager.testTranslate', 'Test translate')}
        </button>
      </div>
      {result && (
        <p className={`mt-2 text-[11px] break-words ${result.ok ? 'text-emerald-400' : 'text-red-400'}`}>
          {result.text}
        </p>
      )}
    </div>
  )
}
