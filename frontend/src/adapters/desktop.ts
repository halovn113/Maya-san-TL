import { useAppStore } from '../stores/app'

export function readImportFile(file: File): Promise<{ name: string; content: string }> {
  return new Promise((resolve, reject) => {
    if (!file.size) return reject(new Error('Empty file or folder'))
    const reader = new FileReader()
    reader.onload = () => resolve({ name: file.name, content: String(reader.result).split(',')[1] })
    reader.onerror = () => reject(new Error('Cannot read file'))
    reader.onabort = () => reject(new Error('File reading cancelled'))
    reader.readAsDataURL(file)
  })
}

export interface DesktopAdapter {
  /** Open a folder selection dialog, returns the selected path or null */
  openFolderDialog(): Promise<string | null>
  /** Open a file selection dialog, returns {name, content: base64} or null */
  openFileDialog(filters?: { name: string; extensions: string[] }[]): Promise<{ name: string; content: string } | null>
  /** Open a file selection dialog returning ONLY the native file path (no base64 RAM read) */
  selectFilePath(filters?: { name: string; extensions: string[] }[]): Promise<string | null>
  /** Open a file save dialog, returns the path or null */
  saveFileDialog(defaultName: string): Promise<string | null>
  trashProjectFolder(path: string): Promise<void>
  copyFile(source: string, destination: string): Promise<void>
  /** Read file contents */
  readFile(path: string): Promise<string>
  /** Write file contents */
  writeFile(path: string, content: string): Promise<void>
  /** Open a file/folder in the OS default application (or file manager) */
  openPath(path: string): Promise<boolean>
  /** Open a URL in the default browser */
  openExternal(url: string): Promise<boolean>
  /** Open the translucent always-on-top Live Screen OCR Overlay window (desktop only) */
  openLiveOverlay(): Promise<boolean>
}

/**
 * Electron IPC adapter.
 * Communicates via window.electronAPI exposed by preload script.
 */
class ElectronAdapter implements DesktopAdapter {
  private get api() {
    return (window as any).electronAPI
  }

  async openFolderDialog(): Promise<string | null> {
    if (!this.api) return null
    try {
      return await this.api.selectFolder()
    } catch {
      return null
    }
  }

  async selectFilePath(filters?: { name: string; extensions: string[] }[]): Promise<string | null> {
    if (!this.api) return null
    try {
      return await this.api.selectFile(filters)
    } catch {
      return null
    }
  }

  async openFileDialog(filters?: { name: string; extensions: string[] }[]): Promise<{ name: string; content: string } | null> {
    if (!this.api) return null
    try {
      const filePath = await this.api.selectFile(filters)
      if (!filePath) return null
      // Electron can read the file and return its content
      const content = await this.api.readFile(filePath)
      // Extract filename from path
      const name = filePath.split(/[\\/]/).pop() || filePath
      return { name, content }
    } catch {
      return null
    }
  }

  async saveFileDialog(defaultName: string): Promise<string | null> {
    if (!this.api) return null
    try {
      return await this.api.saveFile(defaultName)
    } catch {
      return null
    }
  }

  async trashProjectFolder(path: string): Promise<void> {
    if (!this.api) throw new Error('Electron API not available')
    await this.api.trashProjectFolder(path)
  }

  async copyFile(source: string, destination: string): Promise<void> {
    if (!this.api) throw new Error('Electron API not available')
    await this.api.copyFile(source, destination)
  }

  async readFile(path: string): Promise<string> {
    if (!this.api) throw new Error('Electron API not available')
    return this.api.readFile(path)
  }

  async writeFile(path: string, content: string): Promise<void> {
    if (!this.api) throw new Error('Electron API not available')
    await this.api.writeFile(path, content)
  }
  async openPath(path: string): Promise<boolean> {
    if (!this.api) return false
    try {
      const result = await this.api.openPath(path)
      return result?.ok ?? false
    } catch {
      return false
    }
  }

  async openExternal(url: string): Promise<boolean> {
    if (!this.api) return false
    try {
      const result = await this.api.openExternal(url)
      return result?.ok ?? false
    } catch {
      return false
    }
  }

  async openLiveOverlay(): Promise<boolean> {
    if (!this.api?.openOverlay) return false
    try {
      const result = await this.api.openOverlay()
      return result?.ok ?? false
    } catch {
      return false
    }
  }
}

/**
 * Web/browser fallback adapter.
 * Uses showDirectoryPicker() where available, otherwise returns null.
 */
class WebAdapter implements DesktopAdapter {
  async openFolderDialog(): Promise<string | null> {
    // Browser handles do not expose a backend filesystem path. Use manual input.
    return null
  }

  async selectFilePath(): Promise<string | null> {
    return null
  }

  async openFileDialog(filters?: { name: string; extensions: string[] }[]): Promise<{ name: string; content: string } | null> {
    // Attempt native file picker
    if ('showOpenFilePicker' in window) {
      try {
        const options: any = {}
        if (filters && filters.length > 0) {
          options.types = filters.map(f => ({ description: f.name, accept: { 'application/octet-stream': f.extensions.map(e => '.' + e) } }))
        }
        const [handle] = await (window as any).showOpenFilePicker(options)
        const file = await handle.getFile()
        return await readImportFile(file)
      } catch {
        return null
      }
    }
    return null
  }

  async saveFileDialog(_defaultName: string): Promise<string | null> {
    return null
  }

  async trashProjectFolder(_path: string): Promise<void> { throw new Error('Not supported in browser') }

  async copyFile(_source: string, _destination: string): Promise<void> { throw new Error('File system not available in browser') }

  async readFile(_path: string): Promise<string> {
    throw new Error('File system not available in browser')
  }

  async writeFile(_path: string, _content: string): Promise<void> {
    throw new Error('File system not available in browser')
  }
  async openPath(_path: string): Promise<boolean> {
    // Browser cannot open local paths
    return false
  }

  async openExternal(url: string): Promise<boolean> {
    try {
      window.open(url, '_blank')
      return true
    } catch {
      return false
    }
  }

  async openLiveOverlay(): Promise<boolean> {
    return false
  }
}

/**
 * Tauri v2 IPC adapter.
 * Uses @tauri-apps/* plugins + custom Rust commands (zero Node/Electron dependency).
 */
class TauriAdapter implements DesktopAdapter {
  private get dialog() {
    return import('@tauri-apps/plugin-dialog')
  }

  private get fs() {
    return import('@tauri-apps/plugin-fs')
  }

  private get opener() {
    return import('@tauri-apps/plugin-opener')
  }

  private get core() {
    return import('@tauri-apps/api/core')
  }

  async openFolderDialog(): Promise<string | null> {
    try {
      const { open } = await this.dialog
      const selected = await open({ directory: true, multiple: false, title: 'Select Project Folder' })
      return typeof selected === 'string' ? selected : null
    } catch {
      return null
    }
  }

  async selectFilePath(filters?: { name: string; extensions: string[] }[]): Promise<string | null> {
    try {
      const { open } = await this.dialog
      const selected = await open({
        directory: false,
        multiple: false,
        title: 'Select File',
        filters: filters && filters.length > 0 ? filters : undefined,
      })
      return typeof selected === 'string' ? selected : null
    } catch {
      return null
    }
  }

  async openFileDialog(filters?: { name: string; extensions: string[] }[]): Promise<{ name: string; content: string } | null> {
    const filePath = await this.selectFilePath(filters)
    if (!filePath) return null
    try {
      const content = await this.readFile(filePath)
      const name = filePath.split(/[\\/]/).pop() || filePath
      return { name, content }
    } catch {
      return null
    }
  }

  async saveFileDialog(defaultName: string): Promise<string | null> {
    try {
      const { save } = await this.dialog
      const selected = await save({ defaultPath: defaultName, title: 'Save File' })
      return typeof selected === 'string' ? selected : null
    } catch {
      return null
    }
  }

  async trashProjectFolder(path: string): Promise<void> {
    const { invoke } = await this.core
    await invoke('trash_project_folder', { folder: path })
  }

  async copyFile(source: string, destination: string): Promise<void> {
    const { invoke } = await this.core
    await invoke('copy_file_safe', { source, destination })
  }

  async readFile(path: string): Promise<string> {
    const { readFile } = await this.fs
    const bytes = await readFile(path)
    // Convert Uint8Array → base64 string (chunked to avoid call stack overflow on large files)
    let binary = ''
    const chunkSize = 0x8000
    for (let i = 0; i < bytes.length; i += chunkSize) {
      binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize))
    }
    return btoa(binary)
  }

  async writeFile(path: string, content: string): Promise<void> {
    const { writeTextFile } = await this.fs
    await writeTextFile(path, content)
  }

  async openPath(path: string): Promise<boolean> {
    try {
      const { openPath } = await this.opener
      await openPath(path)
      return true
    } catch {
      return false
    }
  }

  async openExternal(url: string): Promise<boolean> {
    try {
      const { openUrl } = await this.opener
      await openUrl(url)
      return true
    } catch {
      return false
    }
  }

  async openLiveOverlay(): Promise<boolean> {
    try {
      const { invoke } = await this.core
      return await invoke<boolean>('open_live_overlay')
    } catch {
      return false
    }
  }
}

let adapter: DesktopAdapter | null = null

export function getDesktopAdapter(): DesktopAdapter {
  if (!adapter) {
    if (typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window) {
      adapter = new TauriAdapter()
    } else if (typeof navigator !== 'undefined' && navigator.userAgent.includes('Electron')) {
      adapter = new ElectronAdapter()
    } else {
      adapter = new WebAdapter()
    }
  }
  return adapter
}

// Prevent accidental navigation when session has unsaved content
if (typeof window !== 'undefined') {
  window.addEventListener('beforeunload', (e) => {
    const session = useAppStore.getState().session
    if (!session?.has_content) return
    e.preventDefault()
    e.returnValue = ''
  })
}
