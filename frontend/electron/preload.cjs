const { contextBridge, ipcRenderer } = require('electron')

/**
 * Preload script — exposes a safe, minimal API to the renderer process.
 * Architecture: React UI → Service Layer → Desktop Adapter → electronAPI → IPC → Main Process
 */
contextBridge.exposeInMainWorld('electronAPI', {
  selectFolder: () => ipcRenderer.invoke('dialog:selectFolder'),

  selectFile: (filters) => ipcRenderer.invoke('dialog:selectFile', filters),
  saveFile: (defaultName) => ipcRenderer.invoke('dialog:saveFile', defaultName),
  trashProjectFolder: (path) => ipcRenderer.invoke('project:trashFolder', path),
  copyFile: (source, destination) => ipcRenderer.invoke('fs:copyFile', source, destination),
  readFile: (path) => ipcRenderer.invoke('fs:readFile', path),
  writeFile: (path, content) => ipcRenderer.invoke('fs:writeFile', path, content),
  openPath: (path) => ipcRenderer.invoke('shell:openPath', path),
  openExternal: (url) => ipcRenderer.invoke('shell:openExternal', url),
  openOverlay: () => ipcRenderer.invoke('overlay:open'),
})
