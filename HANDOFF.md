# 项目交接文档 (`event-type-finder`)

> 本文档为跨电脑（macOS → Windows）协作接续而整理，已严格脱敏：**不包含任何服务器密码、SSH 凭据、API Key 或账号明文密码**。

## 1. 项目概览

**名称**：社会治理事件类型与上报助手（`基层智治报事件优化助手`）  
**定位**：面向基层智治与社区网格治理的事件类型检索、智能分类打分、上报描述优化、多格式知识库管理与双角色权限管理平台。

### 当前仓库与远端

- 默认分支：`main`
- GitHub 远端（`origin`）：`git@github.com:jasonfung-pixel/event-type-finder.git`
- Gitee 远端（`gitee`）：`git@gitee.com:example/event-type-finder.git`
- 每次提交后保持 `origin` 与 `gitee` 双远端同步。

---

## 2. 已实现核心功能清单

### 2.1 事件检索、AI 分类与上报文本优化
- **内置目录规模**：`data/catalog.json` 包含 414 条事件类型、30 个一级分类、4 大板块（数据来源标识已清理地域字样，统一为 `2024年事件类型库`）。
- **多维度检索与 Top 3 推荐**：支持关键词/口语近义词/数字编号检索，结合文本/视觉大模型语义重排，输出 `0–100` 契合度分数与推荐依据。
- **上报文本优化与「再优化」**：
  - 点击「检索优化」同步生成可直接复制的上报描述（含缺要素提示与字数统计）；
  - 支持输入自定义指令（如精简、突出隐患、切换选定分类重拟）调用 `POST /api/optimize` 进行多轮「再优化」；
  - 浏览器 `localStorage` 自动保存最近 20 条历史优化记录，支持随时回看与复制。
- **多模态图片识图**：支持拍照、上传、拖拽、剪贴板粘贴现场图片，先识别图片内容再匹配事件目录。
- **全库目录查看**：底部可折叠 `#librarySection` 浏览全部板块、一级类目与二级/三级标签。

### 2.2 自定义模型配置与多格式知识库热更新
- **浏览器端模型配置**：支持分别配置或共用文字模型与视觉模型（DeepSeek / OpenAI / 通义千问 / 硅基流动 / 自定义 OpenAI 兼容接口），API Key 仅保存在用户浏览器 `localStorage`，并通过 `POST /api/model-test` 验证连通性；留空时回退服务端 `.env` 默认配置。
- **多格式知识库热更新**（仅管理员）：支持 `.pdf`、`.md`、`.csv`、`.tsv`、`.xlsx`、`.docx`、`.json`、`.txt` 上传合并或全量替换（PDF 支持 `fitz` / `pypdf` / `pdftotext` 提取并在必要时回退 LLM 解析），支持下载 CSV 模板与一键恢复默认目录。

### 2.3 双角色认证、RBAC 权限与管理员账号管理
- **认证机制**（`app/auth.py` + `app/server.py`）：
  - PBKDF2-HMAC-SHA256 密码哈希（200,000 次迭代 + 随机 16 字节盐）；
  - 无状态 HMAC-SHA256 签名 `HttpOnly` Cookie（`etf_session`，7 天有效期；检测到 `X-Forwarded-Proto: https` 时自动附加 `; Secure`）；
  - 单 IP 连续 10 次登录失败触发 300 秒限流（`429`）；
  - 未登录访问受保护 API 一律返回 `401 AUTH_REQUIRED`；未登录 `/api/health` 仅返回 `auth_required`、`authenticated`、`user`。
- **角色权限划分**：
  - **`admin`（管理员）**：全功能权限，含更新/重置共享知识库、网页端「账号管理」（查看脱敏账号列表、新增 `admin`/`grid` 账号、一键随机生成密码、内联重置密码、二次确认删除账号）以及个人「修改密码」。
  - **`grid`（网格员）**：可使用检索、AI 识图与优化/再优化、个人本地「模型配置」、底部全库目录及「修改密码」；UI 隐藏且服务端返回 `403 FORBIDDEN` 拦截 `/api/catalog/upload`、`/api/catalog/reset` 及 `/api/auth/users*`。
- **安全护栏**：
  - 管理员不能删除当前自己正在登录的账号；
  - 系统禁止删除最后一个 `admin` 账号；
  - `POST /api/auth/users` 对已存在账号名返回 `409 Conflict`，避免误覆盖。

---

## 3. 代码结构与主要 API 速查

| 文件 | 职责 |
| --- | --- |
| `app/auth.py` | 密码哈希、IP 限流、Token 签发验签、`AuthManager`（增删改查/持久化/CLI） |
| `app/server.py` | 标准库 `ThreadingHTTPServer`，静态资源校验与全套 REST API |
| `app/search.py` | 内存倒排/关键词/近义词检索索引与线程安全热替换 |
| `app/llm.py` | OpenAI 兼容文本/视觉大模型调用、`classify_event`、`optimize_event_description`、`test_model_connection` |
| `app/catalog_manager.py` | 多格式（含 PDF/Office/CSV/MD）目录解析、增量合并、原子写入 |
| `static/index.html` | 登录门禁 `#loginGate`、顶部工具栏（含密码修改/账号管理/模型配置/知识库抽屉）、主工作区与底部目录 |
| `static/app.js` | 全局 `fetch` 401 拦截、权限 UI 控制、检索/AI 分类/再优化、历史记录、管理员账号列表交互 |
| `static/styles.css` | 响应式样式（移动端适配、登录卡片、抽屉面板与角色徽章） |
| `tests/test_catalog_and_search.py` | 24 项本地与 HTTP 端到端测试（检索、解析、模型 mock、认证与 RBAC 账号管理） |

### 认证与管理接口一览
- 公开：`GET /`、`GET /static/*`、`GET /api/auth/me`、`GET /api/health`、`POST /api/auth/login`、`POST /api/auth/logout`
- 需登录（`admin` / `grid`）：`GET /api/catalog`、`GET /api/search`、`POST /api/classify`、`POST /api/optimize`、`POST /api/model-test`、`POST /api/auth/change-password`
- 仅管理员（`admin`，其余 `403`）：`POST /api/catalog/upload`、`POST /api/catalog/reset`、`GET /api/auth/users`、`POST /api/auth/users`、`POST /api/auth/users/reset-password`、`POST /api/auth/users/delete`

---

## 4. 线上生产环境拓扑（两套镜像站点）

两台主机均部署在 Ubuntu 24.04 LTS（Python 3.12.3），代码目录均为 `/opt/event-type-finder`，由 `systemd` 服务 `event-type-finder`（`127.0.0.1:8080`）+ `nginx` 反向代理托管，已安装 `poppler-utils`、`python3-pypdf`、`python3-fitz`：

1. **国内节点（阿里云 ECS）**：
   - 访问域名：https://events.example.com
   - HTTPS：Nginx + Certbot Let's Encrypt ECDSA 证书，配置 `proxy_set_header X-Forwarded-Proto $scheme;`。
2. **境外节点（VPS + Cloudflare）**：
   - 访问域名：https://events.leonfung.xyz
   - HTTPS：Cloudflare Proxy 接入回源至 Nginx `80` 端口。

### 服务器本地保密文件（未入库）
- `/opt/event-type-finder/.env`：服务端默认大模型 Key 与模型配置。
- `/opt/event-type-finder/data/users.json`（`chmod 600`）：各站点独立的账号密码哈希表（两套站点初始密码彼此独立，且国内站点已由用户自行修改）。
- `/opt/event-type-finder/data/.auth_secret`（`chmod 600`）：各站点独立的会话签名密钥。

---

## 5. 在 Windows 上继续开发与发布指南

### 5.1 拉取代码与本地运行测试
```powershell
git clone git@github.com:jasonfung-pixel/event-type-finder.git
cd event-type-finder

# 如同时推送 Gitee，可补加远端：
git remote add gitee git@gitee.com:example/event-type-finder.git

# 运行全量测试（预期 24 项全部 OK）
python -m unittest discover -s tests -v

# 如本机安装了 Node.js，检查前端语法
node --check static/app.js

# 本地启动调试（无 data/users.json 时为本地免登录开发模式）
python -m app.server
```

### 5.2 发布更新到线上服务器的注意事项
- 如在 Windows 打包上传更新服务器 `/opt/event-type-finder`，**务必排除** `.git`、`.env`、`data/users.json`、`data/.auth_secret`、`__pycache__`（以及可选保留线上 `data/catalog.json` 若管理员已通过网页端修改过）。
- 解压更新后在服务器执行：
  ```bash
  cd /opt/event-type-finder
  python3 -m unittest discover -s tests -v
  systemctl restart event-type-finder
  systemctl is-active event-type-finder nginx
  ```
- 如需在服务器命令行重置或新增账号：
  ```bash
  cd /opt/event-type-finder
  python3 -m app.auth set-user <username> <admin|grid> <password> [display_name]
  ```
- 在 Windows Antigravity 新开对话继续工作时，直接向助手提供一句提示（例如：`请先查看 HANDOFF.md，这是项目交接上下文，我们继续开发/部署...`），需要操作服务器时再单独把对应的 SSH 凭据发给当前会话即可。

---

## 6. 跨平台客户端工程（Windows / macOS / Android）

- **`clients/`**：包含桌面端（Electron：`desktop/main.js`、`desktop/preload.js`、`desktop/electron-builder.yml`）与安卓端（Capacitor：`capacitor.config.json`、`android/`），通过 `clients/scripts/prepare-web.mjs` 从 `static/` 与 `data/catalog.json` 单一真源打包静态资源。
- **混合双模引擎（`static/offline-engine.js`）**：
  - 云端模式：通过 `Authorization: Bearer <token>`（及本地应用专属 CORS）连接 `https://events.example.com`、`https://events.leonfung.xyz` 或自定义服务器，并自动缓存 `/api/catalog` 到本地；
  - 离线模式：未联网时一键进入离线单机模式，在本地执行与 `app/search.py` 对齐的同义词检索、0–100 契合度打分与标准上报模板生成，若配置了个人模型 API Key 也可直连大模型。
- **三端构建命令与 GitHub Actions（`.github/workflows/build-apps.yml`）**：
  - 离线测试：`cd clients && npm run test:offline`
  - macOS 本地构建：`cd clients && CSC_IDENTITY_AUTO_DISCOVERY=false npm run desktop:build:mac`
  - Windows / macOS / Android（`.exe` + `.dmg` + `.apk`）云端构建：推送至 GitHub `main`（或打 `v*` 标签触发 Release）自动构建并输出安装包产物。
