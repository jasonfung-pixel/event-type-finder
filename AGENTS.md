# Workspace Instructions — 社会治理事件类型与上报助手 (`event-type-finder`)

- **语言偏好**：默认使用中文回复。
- **跨设备交接背景**：本项目最初在 macOS 完成核心开发与双机部署，现已在 Git 仓库根目录维护脱敏交接文档 [HANDOFF.md](./HANDOFF.md)。在新设备（如 Windows）开启会话时，如需了解历史决策、生产环境架构或部署规范，请优先阅读 `HANDOFF.md`。
- **核心架构约束**：
  - Python 后端基于标准库 `http.server`（入口 `python3 -m app.server`，监听 `8080`），无外部框架强依赖；注意保持 Python 3.9+ / 3.12 兼容（新文件保留 `from __future__ import annotations`）。
  - 前端为原生 HTML / CSS / ES6 JS（`static/`），修改 `static/styles.css` 或 `static/app.js` 后记得同步递增 `static/index.html` 的 `?v=...` 查询版本号并执行 `node --check static/app.js`。
  - **认证与权限安全**：
    - 当 `data/users.json` 存在有效用户时自动开启登录门禁（`AuthManager.enabled`）。
    - `admin` 拥有知识库上传/重置（`/api/catalog/upload`、`/api/catalog/reset`）与账号管理（`/api/auth/users*`）权限；`grid` 角色访问上述接口必须返回 `403 FORBIDDEN`，前端同步隐藏对应入口。
    - 严禁删除当前登录管理员账号或最后一个管理员账号。
    - 无 `users.json` 的本地测试模式（如 `HTTPServerTests` 传入临时不存在的 `users_path`）必须保持兼容，不依赖生产账号文件。
- **发布与安全铁律**：
  - `.env`、`data/users.json`、`data/.auth_secret` 已加入 `.gitignore`，**绝对禁止**将任何 API Key、服务器 SSH 凭据或账号密码写入代码、文档或 Git 提交。
  - 更新线上服务器代码时，**严禁覆盖**服务器 `/opt/event-type-finder/` 下的 `.env`、`data/users.json`、`data/.auth_secret` 以及用户通过网页端热更新的 `data/catalog.json`（除非明确需要重置目录）。
- **验证要求**：每次修改代码后必须运行全量测试并确认通过：
  - `node --check static/app.js`
  - `python3 -m unittest discover -s tests -v`（Windows 上用 `python -m unittest discover -s tests -v`）
