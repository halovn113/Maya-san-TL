/**
 * AiSettingsDialog — compatibility wrapper around the new ModelManagerDialog.
 * Keeps the original export name so existing callers (App.tsx) don't change.
 */
import ModelManagerDialog from './model/ModelManagerDialog'

export default function AiSettingsDialog(props: { projectId: string; show: boolean; onClose: () => void }) {
  return <ModelManagerDialog {...props} />
}
