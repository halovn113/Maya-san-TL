const { app, BrowserWindow, dialog, ipcMain, shell } = require('electron')
const path = require('path')
const fs = require('fs/promises')
// Suppress harmless Autofill DevTools errors (Chromium feature not bundled in Electron)
app.commandLine.appendSwitch('disable-features', 'AutofillAddressImport,AutofillServerCommunication');

let mainWindow

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1280,
    height: 800,
    minWidth: 900,
    minHeight: 600,
    title: 'Maya-san TL',
    icon: path.join(__dirname, '..', 'public', 'assets', 'maya-icon.ico'),
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      preload: path.join(__dirname, 'preload.cjs'),
    },
  })

  if (process.env.NODE_ENV === 'development' || process.argv.includes('--dev')) {
    mainWindow.loadURL('http://localhost:5173')
    mainWindow.webContents.openDevTools()
  } else {
    mainWindow.loadFile(path.join(__dirname, '..', 'dist', 'index.html'))
  }
}

// ─── IPC Handlers ──────────────────────────────────────────

ipcMain.handle('dialog:selectFolder', async () => {
  if (!mainWindow) return null
  const result = await dialog.showOpenDialog(mainWindow, {
    properties: ['openDirectory'],
    title: 'Select Project Folder',
  })
  if (result.canceled || result.filePaths.length === 0) return null
  return result.filePaths[0]
})

ipcMain.handle('dialog:selectFile', async (_event, filters) => {
  if (!mainWindow) return null
  const dialogFilters = Array.isArray(filters) && filters.length > 0
    ? [...filters, { name: 'All Files', extensions: ['*'] }]
    : [
        { name: 'Supported Files', extensions: ['epub', 'docx', 'pdf', 'txt', 'srt', 'ass', 'ssa', 'vtt', 'md'] },
        { name: 'All Files', extensions: ['*'] },
      ]
  const result = await dialog.showOpenDialog(mainWindow, {
    properties: ['openFile'],
    title: 'Select File',
    filters: dialogFilters,
  })
  if (result.canceled || result.filePaths.length === 0) return null
  return result.filePaths[0]
})

ipcMain.handle('dialog:saveFile', async (_event, defaultName) => {
  if (!mainWindow) return null
  await fs.mkdir(path.dirname(defaultName), { recursive: true })
  const result = await dialog.showSaveDialog(mainWindow, {
    defaultPath: defaultName,
    title: 'Save File',
  })
  if (result.canceled) return null
  return result.filePath
})

ipcMain.handle('project:trashFolder', async (_event, folder) => {
  const resolved = path.resolve(folder)
  if (resolved === path.parse(resolved).root) throw new Error('Cannot remove a drive root')
  const stat = await fs.lstat(resolved)
  if (!stat.isDirectory() || stat.isSymbolicLink()) throw new Error('Invalid project folder')
  const config = JSON.parse(await fs.readFile(path.join(resolved, 'config.json'), 'utf8'))
  if (!config.name || !(await fs.stat(path.join(resolved, 'source'))).isDirectory()) throw new Error('Invalid project folder')
  await shell.trashItem(resolved)
})

ipcMain.handle('fs:copyFile', async (_event, source, destination) => {
  if (path.resolve(source).toLowerCase() === path.resolve(destination).toLowerCase()) {
    return
  }
  await fs.mkdir(path.dirname(destination), { recursive: true })
  await fs.copyFile(source, destination)
})

ipcMain.handle('fs:readFile', async (_event, filePath) => {
  try {
    const buffer = await fs.readFile(filePath)
    // Return as base64 so binary files (epub, docx) are preserved
    return buffer.toString('base64')
  } catch (err) {
    throw new Error(`Failed to read file: ${err.message}`)
  }
})

ipcMain.handle('fs:writeFile', async (_event, filePath, content) => {
  try {
    await fs.writeFile(filePath, content, 'utf-8')
  } catch (err) {
    throw new Error(`Failed to write file: ${err.message}`)
  }
})

ipcMain.handle('shell:openPath', async (_event, filePath) => {
  try {
    const result = await shell.openPath(filePath)
    return { ok: result === '' }
  } catch (err) {
    return { ok: false, error: err.message }
  }
})

ipcMain.handle('shell:openExternal', async (_event, url) => {
  try {
    await shell.openExternal(url)
    return { ok: true }
  } catch (err) {
    return { ok: false, error: err.message }
  }
})

let overlayWindow = null
ipcMain.handle('overlay:open', async () => {
  if (overlayWindow && !overlayWindow.isDestroyed()) {
    overlayWindow.focus()
    return { ok: true }
  }
  overlayWindow = new BrowserWindow({
    width: 680,
    height: 220,
    frame: false,
    transparent: true,
    alwaysOnTop: true,
    resizable: true,
    hasShadow: false,
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
    },
  })
  overlayWindow.setAlwaysOnTop(true, 'screen-saver')
  overlayWindow.loadFile(path.join(__dirname, 'overlay.html'))
  overlayWindow.on('closed', () => { overlayWindow = null })
  return { ok: true }
})
// ─── App Lifecycle ─────────────────────────────────────────

app.whenReady().then(createWindow)

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit()
})

app.on('activate', () => {
  if (BrowserWindow.getAllWindows().length === 0) createWindow()
})
