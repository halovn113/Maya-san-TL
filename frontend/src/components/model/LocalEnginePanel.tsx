/**
 * LocalEnginePanel — llama.cpp local engine status + GPU acceleration install.
 * Extracted from the original AiSettingsDialog.
 */
import { useState, useEffect } from 'react'
import { useI18n } from '../../hooks/useI18n'
import {
  getHardwareInfo, getEngineUpdates, installGpuEngine,
  type HardwareInfo, type EngineUpdates,
} from '../../services/api'

export function LocalEnginePanel() {
  const { t } = useI18n()
  const [hardwareInfo, setHardwareInfo] = useState<HardwareInfo | null>(null)
  const [engineUpdates, setEngineUpdates] = useState<EngineUpdates | null>(null)
  const [engineInstalling, setEngineInstalling] = useState(false)
  const [engineInstallLog, setEngineInstallLog] = useState<string[]>([])
  const [engineInstallDone, setEngineInstallDone] = useState(false)
  const [expanded, setExpanded] = useState(false)

  const load = () => {
    getHardwareInfo().then(setHardwareInfo).catch(() => {})
    getEngineUpdates().then(setEngineUpdates).catch(() => {})
  }

  // Load engine info once when expanded (not during render).
  useEffect(() => {
    if (expanded && hardwareInfo === null) load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [expanded])

  const handleInstallGpu = async () => {
    setEngineInstalling(true)
    setEngineInstallLog([])
    setEngineInstallDone(false)
    try {
      const res = await installGpuEngine()
      if (res.status === 'unsupported') {
        setEngineInstallLog(prev => [...prev, res.message || 'Unsupported'])
        setEngineInstalling(false)
        return
      }
    } catch (e: any) {
      setEngineInstallLog(prev => [...prev, `Error: ${e.message}`])
      setEngineInstalling(false)
    }
  }

  return (
    <div className="border-t border-line pt-3">
      <button onClick={() => { setExpanded(!expanded); if (!hardwareInfo) load() }}
        className="flex items-center gap-1 text-xs text-muted hover:text-ink/80 transition-colors">
        <span>{expanded ? '\u25BC' : '\u25B6'}</span>
        {t('modelManager.localEngine', 'Local Engine')}
      </button>
      {expanded && (
        <div className="mt-2 space-y-2">
          {hardwareInfo === null ? (
            <p className="text-xs text-muted">{t('modelManager.checking', 'Checking...')}</p>
          ) : (
            <>
              <div className="flex items-center justify-between">
                <span className="text-xs text-ink/80">llama-cpp-python</span>
                <span className={`text-xs ${hardwareInfo.llama_cpp_installed ? 'text-emerald-400' : 'text-amber-400'}`}>
                  {hardwareInfo.llama_cpp_installed ? 'Installed' : 'Not installed'}
                </span>
              </div>
              {hardwareInfo.llama_cpp_version && (
                <p className="text-[10px] text-muted/60">v{hardwareInfo.llama_cpp_version}</p>
              )}

              <div className="flex items-center justify-between">
                <span className="text-xs text-ink/60">
                  {hardwareInfo.gpu_backend === 'none'
                    ? 'CPU only'
                    : hardwareInfo.gpu_backend.toUpperCase()}
                </span>
                {hardwareInfo.gpu_name && (
                  <span className="text-[10px] text-muted/60">{hardwareInfo.gpu_name}</span>
                )}
              </div>

              {engineInstallLog.length > 0 && (
                <div className="mt-1 max-h-24 overflow-y-auto bg-black/30 rounded p-1.5 text-[10px] text-emerald-300 font-mono">
                  {engineInstallLog.map((line, i) => (
                    <div key={i}>{line}</div>
                  ))}
                </div>
              )}

              {hardwareInfo.gpu_backend !== 'none' && !hardwareInfo.gpu_backend?.includes('cpu') && (
                <button
                  onClick={handleInstallGpu}
                  disabled={engineInstalling}
                  className="px-3 py-1 text-xs bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 text-white rounded transition-colors mt-1"
                >
                  {engineInstalling
                    ? 'Installing...'
                    : engineInstallDone
                    ? 'GPU enabled. Restart to apply.'
                    : 'Install GPU acceleration'}
                </button>
              )}

              {engineUpdates && engineUpdates.pypi_update_available && (
                <div className="flex items-center gap-2 mt-1">
                  <span className="text-[10px] text-amber-400">
                    Update available: v{engineUpdates.pypi_latest}
                    {engineUpdates.installed ? ` (installed: v${engineUpdates.installed})` : ''}
                  </span>
                </div>
              )}

              {engineUpdates?.llama_cpp_latest_tag && (
                <p className="text-[10px] text-muted/60 mt-1">
                  llama.cpp {engineUpdates.llama_cpp_latest_tag} — new features may arrive in next release
                </p>
              )}
            </>
          )}
        </div>
      )}
    </div>
  )
}
