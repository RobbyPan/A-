// Electron 入口：启动本地 Python 数据服务，等它就绪后加载页面。
const { app, BrowserWindow, Menu, dialog, shell } = require('electron');
const { spawn, spawnSync, execFile } = require('child_process');
const fs = require('fs');
const http = require('http');
const net = require('net');
const path = require('path');

// 开发时后端代码在仓库根目录；打包后在 resources/backend。
// 不用 app.isPackaged 判断：部分 Electron 启动方式下它并不可靠。
const PACKAGED_BACKEND = path.join(process.resourcesPath, 'backend');
const PACKAGED = fs.existsSync(path.join(PACKAGED_BACKEND, 'app.py'));
const BACKEND_DIR = PACKAGED ? PACKAGED_BACKEND : path.resolve(__dirname, '..');

let backend = null;
let backendError = null;
let mainWindow = null;
let quitting = false;

function logFile() {
  return path.join(app.getPath('userData'), 'backend.log');
}

function appendLog(chunk) {
  try {
    fs.appendFileSync(logFile(), chunk.toString());
  } catch (err) {
    // 日志写不进去不影响主流程
  }
}

function readTail(maxBytes) {
  try {
    const text = fs.readFileSync(logFile(), 'utf-8');
    return text.slice(-maxBytes);
  } catch (err) {
    return '(暂无日志)';
  }
}

function getFreePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const { port } = server.address();
      server.close(() => resolve(port));
    });
  });
}

function ping(url) {
  return new Promise((resolve) => {
    const req = http.get(url, { timeout: 1200 }, (res) => {
      res.resume();
      resolve(res.statusCode === 200);
    });
    req.on('error', () => resolve(false));
    req.on('timeout', () => {
      req.destroy();
      resolve(false);
    });
  });
}

async function waitForServer(url, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (backendError) {
      return false;
    }
    if (await ping(url)) {
      return true;
    }
    await new Promise((resolve) => setTimeout(resolve, 400));
  }
  return false;
}

function probePython(cmd, args) {
  const probe = spawnSync(cmd, [...args, '--version'], {
    windowsHide: true,
    encoding: 'utf8',
  });
  appendLog(
    `[python] probe ${cmd}: status=${probe.status} error=${
      probe.error ? probe.error.message : 'none'
    }\n`
  );
  return !probe.error && probe.status === 0;
}

function findPythonOnWindows() {
  const whereExe = path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'where.exe');
  const found = spawnSync(whereExe, ['python'], { windowsHide: true, encoding: 'utf8' });
  if (!found.error && found.status === 0) {
    const line = found.stdout
      .split(/\r?\n/)
      .map((item) => item.trim())
      .filter((item) => item && item.toLowerCase().endsWith('python.exe'))[0];
    if (line && fs.existsSync(line)) {
      return line;
    }
  }
  const base = process.env.LOCALAPPDATA
    ? path.join(process.env.LOCALAPPDATA, 'Programs', 'Python')
    : null;
  if (base && fs.existsSync(base)) {
    const versions = fs
      .readdirSync(base)
      .filter((name) => /^Python\d+$/.test(name))
      .sort()
      .reverse();
    for (const version of versions) {
      const exe = path.join(base, version, 'python.exe');
      if (fs.existsSync(exe)) {
        return exe;
      }
    }
  }
  return null;
}

function resolvePython() {
  if (process.env.A_SHARE_PYTHON) {
    return { cmd: process.env.A_SHARE_PYTHON, args: [] };
  }
  // Windows 下优先用绝对路径，避免 PATH 中的商店别名导致 spawn ENOENT
  if (process.platform === 'win32') {
    const absolute = findPythonOnWindows();
    if (absolute) {
      appendLog(`[python] resolved: ${absolute}\n`);
      return { cmd: absolute, args: [] };
    }
  }
  const candidates =
    process.platform === 'win32'
      ? [
          { cmd: 'python', args: [] },
          { cmd: 'py', args: ['-3'] },
        ]
      : [
          { cmd: 'python3', args: [] },
          { cmd: 'python', args: [] },
        ];
  for (const candidate of candidates) {
    if (probePython(candidate.cmd, candidate.args)) {
      return candidate;
    }
  }
  return candidates[0];
}

function startBackend(port) {
  const { cmd, args } = resolvePython();
  const fullArgs = [...args, 'app.py', '--no-browser', '--port', String(port)];
  const env = {
    ...process.env,
    PYTHONIOENCODING: 'utf-8',
    PYTHONUNBUFFERED: '1',
  };
  if (PACKAGED) {
    // 安装目录只读，数据库/报告放到用户目录
    env.A_SHARE_DATA_DIR = path.join(app.getPath('userData'), 'data');
    env.A_SHARE_OUTPUT_DIR = path.join(app.getPath('userData'), 'output');
  }

  appendLog(`\n[${new Date().toISOString()}] start: ${cmd} ${fullArgs.join(' ')}\n`);
  appendLog(`[backend] cwd=${BACKEND_DIR} exists=${fs.existsSync(BACKEND_DIR)}\n`);
  backendError = null;
  backend = spawn(cmd, fullArgs, {
    cwd: BACKEND_DIR,
    windowsHide: true,
    env,
  });
  backend.stdout.on('data', appendLog);
  backend.stderr.on('data', appendLog);
  backend.on('error', (err) => {
    backendError = err.message;
    appendLog(`[backend] spawn error: ${err.message}\n`);
  });
  backend.on('exit', (code) => {
    appendLog(`[${new Date().toISOString()}] backend exit: ${code}\n`);
    backend = null;
    if (!quitting) {
      backendError = backendError || `backend exited with code ${code}`;
    }
    if (!quitting && mainWindow && !mainWindow.isDestroyed()) {
      dialog.showMessageBox(mainWindow, {
        type: 'error',
        title: '数据服务已退出',
        message: '本地数据服务意外退出，请重新启动应用。',
        detail: `日志：${logFile()}`,
      });
    }
  });
}

function stopBackend() {
  quitting = true;
  if (!backend || backend.killed) {
    backend = null;
    return;
  }
  const { pid } = backend;
  if (process.platform === 'win32') {
    execFile('taskkill', ['/pid', String(pid), '/T', '/F'], () => {});
  } else {
    backend.kill('SIGTERM');
  }
  backend = null;
}

async function createWindow() {
  const port = await getFreePort();
  const base = `http://127.0.0.1:${port}`;
  startBackend(port);

  const ready = await waitForServer(`${base}/api/status`, 40000);
  if (!ready) {
    dialog.showErrorBox(
      '启动失败',
      '本地数据服务未能在 40 秒内启动。\n' +
        '请确认已安装 Python 3，并已执行 pip install -r requirements.txt。\n\n' +
        `日志：${logFile()}\n\n` +
        readTail(3000)
    );
    app.quit();
    return;
  }

  mainWindow = new BrowserWindow({
    width: 1400,
    height: 920,
    minWidth: 1024,
    minHeight: 700,
    title: 'A股宽基指数估值温度',
    backgroundColor: '#f6f7fb',
    autoHideMenuBar: true,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  mainWindow.loadURL(`${base}/`);
  mainWindow.on('closed', () => {
    mainWindow = null;
  });
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url);
    return { action: 'deny' };
  });

  if (process.argv.includes('--smoke')) {
    mainWindow.webContents.once('did-finish-load', () => {
      console.log('SMOKE_OK');
      setTimeout(() => app.quit(), 1500);
    });
  }
}

const hasLock = app.requestSingleInstanceLock();
if (!hasLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) {
        mainWindow.restore();
      }
      mainWindow.focus();
    }
  });

  app.whenReady().then(() => {
    Menu.setApplicationMenu(null);
    createWindow();
  });

  app.on('activate', () => {
    if (!mainWindow) {
      createWindow();
    }
  });

  app.on('window-all-closed', () => {
    app.quit();
  });

  app.on('before-quit', stopBackend);
}
