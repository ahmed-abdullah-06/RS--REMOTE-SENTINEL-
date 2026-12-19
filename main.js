// ============================================================
//  R.S. - Red Shirt AI Assistant v2.0
//  main.js — Electron entry point
// ============================================================

const { app, BrowserWindow, ipcMain } = require('electron')
const path = require('path')
const { spawn } = require('child_process')

let mainWindow
let pythonServer

// --- Start Python Flask server ---
function startPythonServer() {
    const serverPath = app.isPackaged
        ? path.join(process.resourcesPath, 'rs_server.exe')
        : path.join(__dirname, 'dist', 'rs_server.exe')

    pythonServer = spawn(serverPath, [], {
        cwd: app.isPackaged
            ? process.resourcesPath
            : path.join(__dirname, 'dist')
    })

    pythonServer.stdout.on('data', (data) => {
        console.log(`Python: ${data}`)
    })
    pythonServer.stderr.on('data', (data) => {
        console.log(`Python Error: ${data}`)
    })
}

// --- Create main window ---
function createWindow() {
    mainWindow = new BrowserWindow({
        width: 1500,
        height: 880,
        minWidth: 1280,
        minHeight: 720,
        frame: false,          // Custom title bar
        transparent: false,
        backgroundColor: '#080808',
        icon: path.join(__dirname, 'app/icon.png'),
        webPreferences: {
            nodeIntegration: true,
            contextIsolation: false,
            preload: path.join(__dirname, 'app/renderer.js')
        },
        show: false            // Show after ready
    })

    mainWindow.loadFile('app/index.html')

    // Show when ready
    mainWindow.once('ready-to-show', () => {
        mainWindow.show()
    })

    // Open DevTools for debugging (remove later)
    // mainWindow.webContents.openDevTools()
}

// --- App events ---
app.whenReady().then(() => {
    startPythonServer()

    // Wait for server to start then open window
    setTimeout(createWindow, 2000)
})

app.on('window-all-closed', () => {
    // Kill Python server when app closes
    if (pythonServer) {
        pythonServer.kill()
    }
    app.quit()
})

// --- Window controls ---
ipcMain.on('minimize-window', () => {
    mainWindow.minimize()
})

ipcMain.on('maximize-window', () => {
    if (mainWindow.isMaximized()) {
        mainWindow.unmaximize()
    } else {
        mainWindow.maximize()
    }
})

ipcMain.on('close-window', () => {
    if (pythonServer) {
        pythonServer.kill()
    }
    app.quit()
})