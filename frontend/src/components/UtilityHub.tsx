/**
 * UtilityHub — one-page toolbox for quick, project-less tasks.
 *
 * Inspired by LinguaGacha's utility-first UX. Each card is a labeled
 * entry point (no icon-only discovery). Cards that need a project are
 * disabled with a reason until one is open.
 */
import { useI18n } from '../hooks/useI18n'
import { Icons } from './Icons'
import type { ProjectData } from '../services/api'

interface UtilityHubProps {
  project: ProjectData | null
  onOpenInstant: () => void
  onOpenFast: () => void
  onOpenSubtitleAlign: () => void
  onOpenModelManager: () => void
  onOpenDirectorTasks: () => void
  onOpenImportPreset: () => void
  onOpenProject: () => void
  onNavigateTranslation: () => void
}

interface UtilityCardProps {
  icon: React.ReactNode
  title: string
  description: string
  badge?: string
  disabled?: boolean
  disabledReason?: string
  onClick: () => void
}

function UtilityCard({ icon, title, description, badge, disabled, disabledReason, onClick }: UtilityCardProps) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      title={disabled ? disabledReason : undefined}
      className={`flex flex-col items-start gap-2 p-4 rounded-xl border border-line bg-surface/50 text-left transition-all ${
        disabled
          ? 'opacity-50 cursor-not-allowed'
          : 'hover:border-accent/40 hover:bg-surface hover:-translate-y-0.5 cursor-pointer'
      }`}
    >
      <div className="flex items-center justify-between w-full">
        <span className="text-accent">{icon}</span>
        {badge && (
          <span className="text-[9px] uppercase tracking-widest px-1.5 py-0.5 rounded-full bg-accent/10 text-accent">
            {badge}
          </span>
        )}
      </div>
      <span className="text-sm font-medium text-ink">{title}</span>
      <span className="text-[11px] text-muted leading-relaxed">{description}</span>
      {disabled && disabledReason && (
        <span className="text-[10px] text-muted/70 italic">{disabledReason}</span>
      )}
    </button>
  )
}

export function UtilityHub({
  project,
  onOpenInstant,
  onOpenFast,
  onOpenSubtitleAlign,
  onOpenModelManager,
  onOpenDirectorTasks,
  onOpenImportPreset,
  onOpenProject,
  onNavigateTranslation,
}: UtilityHubProps) {
  const { t } = useI18n()
  const hasProject = !!project

  return (
    <div className="flex-1 overflow-y-auto p-6">
      <div className="max-w-4xl mx-auto flex flex-col gap-6">
        <div>
          <h2 className="text-lg font-display font-semibold text-ink">
            {t('utilities.title', 'Utilities')}
          </h2>
          <p className="text-xs text-muted mt-1">
            {t('utilities.subtitle', 'Quick tools that work without a project, unless stated.')}
          </p>
        </div>

        {/* ─── Mode explainer ─────────────────────────────── */}
        <div className="rounded-xl border border-line bg-surface/50 p-4">
          <div className="text-xs font-semibold text-ink mb-2">
            {t('utilities.modeGuideTitle', 'Translation mode guide')}
          </div>
          <ul className="text-[11px] text-muted flex flex-col gap-1.5">
            <li>
              <span className="text-amber-400 font-medium">{t('utilities.modeInstant', 'Instant')}</span>{' '}
              — {t('utilities.modeInstantDesc', 'MT / understand-only. No context.')}
            </li>
            <li>
              <span className="text-blue-400 font-medium">{t('utilities.modeFast', 'Fast')}</span>{' '}
              — {t('utilities.modeFastDesc', 'Bare AI draft, no Director memory.')}
            </li>
            <li>
              <span className="text-emerald-400 font-medium">{t('utilities.modeAi', 'AI')}</span>{' '}
              — {t('utilities.modeAiDesc', 'Full project pipeline with context. AI has Fast / Balanced / Quality tiers.')}
            </li>
          </ul>
        </div>

        {/* ─── Quick Translate ────────────────────────────── */}
        <section>
          <h3 className="text-xs uppercase tracking-widest text-muted/70 mb-2">
            {t('utilities.quickTranslate', 'Quick Translate')}
          </h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            <UtilityCard
              icon={<Icons.Zap size={18} />}
              title={t('utilities.instantTitle', 'Instant Translate')}
              description={t('utilities.instantDesc', 'Offline/MT-style quick translation. No context.')}
              badge={t('utilities.noContext', 'No context')}
              onClick={onOpenInstant}
            />
            <UtilityCard
              icon={<Icons.Sparkles size={18} />}
              title={t('utilities.fastTitle', 'Fast Translate')}
              description={t('utilities.fastDesc', 'Bare AI. No Director memory.')}
              badge={t('utilities.bareAi', 'Bare AI')}
              onClick={onOpenFast}
            />
            <UtilityCard
              icon={<Icons.Brain size={18} />}
              title={t('utilities.fullAiTitle', 'Full AI Translate')}
              description={t('utilities.fullAiDesc', 'Director + memory + AI tier.')}
              disabled={!hasProject}
              disabledReason={t('utilities.needProject', 'Open a project first')}
              onClick={onNavigateTranslation}
            />
          </div>
        </section>

        {/* ─── Utilities ──────────────────────────────────── */}
        <section>
          <h3 className="text-xs uppercase tracking-widest text-muted/70 mb-2">
            {t('utilities.utilities', 'Utilities')}
          </h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            <UtilityCard
              icon={<Icons.Columns size={18} />}
              title={t('utilities.subtitleAlignTitle', 'Subtitle Align')}
              description={t('utilities.subtitleAlignDesc', 'Source dialogue + reference timing.')}
              onClick={onOpenSubtitleAlign}
            />
            <UtilityCard
              icon={<Icons.Brain size={18} />}
              title={t('utilities.glossaryTitle', 'Glossary Extract')}
              description={t('utilities.glossaryDesc', 'Extract glossary from text or a project file.')}
              onClick={onOpenDirectorTasks}
            />
            <UtilityCard
              icon={<Icons.CheckCircle size={18} />}
              title={t('utilities.consistencyTitle', 'Consistency Check')}
              description={t('utilities.consistencyDesc', 'Checks latest project session.')}
              disabled={!hasProject}
              disabledReason={t('utilities.needProject', 'Open a project first')}
              onClick={onOpenDirectorTasks}
            />
            <UtilityCard
              icon={<Icons.Upload size={18} />}
              title={t('utilities.importPresetTitle', 'Import Preset')}
              description={t('utilities.importPresetDesc', 'Pick a preset to guide file parsing.')}
              onClick={onOpenImportPreset}
            />
            <UtilityCard
              icon={<Icons.RefreshCw size={18} />}
              title={t('utilities.importTitle', 'Import / Export')}
              description={t('utilities.importDesc', 'Project file tools.')}
              disabled={!hasProject}
              disabledReason={t('utilities.needProject', 'Open a project first')}
              onClick={onOpenProject}
            />
            <UtilityCard
              icon={<Icons.Plug size={18} />}
              title={t('utilities.modelManagerTitle', 'AI Providers')}
              description={t('utilities.modelManagerDesc', 'Configure providers for Director / Translator / Assistant.')}
              onClick={onOpenModelManager}
            />
          </div>
        </section>

        {/* ─── Projects ───────────────────────────────────── */}
        <section>
          <h3 className="text-xs uppercase tracking-widest text-muted/70 mb-2">
            {t('utilities.projects', 'Projects')}
          </h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <UtilityCard
              icon={<Icons.FolderOpen size={18} />}
              title={t('utilities.openProjectTitle', 'Open Project')}
              description={t('utilities.openProjectDesc', 'Recent projects and project workspace.')}
              onClick={onOpenProject}
            />
          </div>
        </section>
      </div>
    </div>
  )
}
