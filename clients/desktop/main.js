const { app, BrowserWindow, Menu, ipcMain, net, shell } = require("electron");
const path = require("node:path");

let mainWindow = null;

function buildAppMenu() {
  if (process.platform !== "darwin") {
    Menu.setApplicationMenu(null);
    return;
  }
  const template = [
    {
      label: app.name,
      submenu: [
        { role: "about", label: "关于事件上报助手" },
        { type: "separator" },
        { role: "quit", label: "退出" },
      ],
    },
    {
      label: "编辑",
      submenu: [
        { role: "undo", label: "撤销" },
        { role: "redo", label: "重做" },
        { type: "separator" },
        { role: "cut", label: "剪切" },
        { role: "copy", label: "复制" },
        { role: "paste", label: "粘贴" },
        { role: "selectAll", label: "全选" },
      ],
    },
    {
      label: "视图",
      submenu: [
        { role: "reload", label: "刷新" },
        { role: "toggleDevTools", label: "开发者工具" },
        { type: "separator" },
        { role: "resetZoom", label: "重置缩放" },
        { role: "zoomIn", label: "放大" },
        { role: "zoomOut", label: "缩小" },
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

function createWindow() {
  const iconPath = path.join(__dirname, "..", "resources", "icon.png");
  mainWindow = new BrowserWindow({
    width: 1180,
    height: 820,
    minWidth: 380,
    minHeight: 620,
    title: "社会治理事件类型与上报助手",
    icon: iconPath,
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
    },
  });

  mainWindow.loadFile(path.join(__dirname, "..", "dist-web", "index.html"));

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//i.test(url)) {
      shell.openExternal(url);
    }
    return { action: "deny" };
  });

  mainWindow.on("closed", () => {
    mainWindow = null;
  });
}

ipcMain.handle("etf:http-request", async (_event, opts = {}) => {
  const targetUrl = String(opts.url || "");
  if (!/^https?:\/\//i.test(targetUrl)) {
    throw new Error("Invalid URL protocol");
  }
  const timeoutMs = Math.max(3000, Math.min(120000, Number(opts.timeoutMs || 45000)));
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const fetchOpts = {
      method: String(opts.method || "GET").toUpperCase(),
      headers: opts.headers || {},
      signal: controller.signal,
    };
    if (opts.body !== undefined && opts.body !== null && fetchOpts.method !== "GET" && fetchOpts.method !== "HEAD") {
      fetchOpts.body = String(opts.body);
    }
    const resp = await net.fetch(targetUrl, fetchOpts);
    const text = await resp.text();
    const outHeaders = {};
    resp.headers.forEach((value, key) => {
      outHeaders[key] = value;
    });
    return {
      ok: resp.ok,
      status: resp.status,
      text,
      headers: outHeaders,
    };
  } finally {
    clearTimeout(timer);
  }
});

app.whenReady().then(() => {
  buildAppMenu();
  createWindow();

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createWindow();
    }
  });
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});
