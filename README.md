# 社会治理事件类型与上报助手

面向基层智治与社区网格治理场景的轻量级事件分类检索与上报文本优化平台（Python 标准库零强制依赖后端 + 移动端自适应前端）。

## 核心功能

- **全库契合度推荐（Top 3 打分）**：跨全部板块与一级分类直接匹配，结合本地同义词、编号精确匹配及可选 AI 语义重排，输出 `0–100` 契合度打分与判别依据。
- **上报文字优化 + 再优化 + 历史保留**：
  - 点击「检索优化」同步生成可直接复制的标准上报文本（支持点位缺失提示与实时字数统计）；
  - 支持输入自定义优化要求（如精简字数、突出隐患、调整语气）反复「再优化」，并自动在浏览器保留最近 20 条优化历史记录，随时回溯选用或复制。
- **多模态图片识别**：支持上传、手机拍照、拖拽及剪贴板粘贴现场照片，先识别图片文字与问题线索，再映射到真实目录分类。
- **自定义模型 Key**：可在网页「模型配置」中为文字模型和图形模型分别配置或共用兼容 OpenAI 接口的 Base URL、模型名与 API Key（仅存当前浏览器，支持一键测试连通性；留空走服务端默认配置）。
- **多格式知识库热更新**：支持在网页「更新知识库」上传 `.pdf`、`.md`、`.csv`、`.tsv`、`.xlsx`、`.docx`、`.json`、`.txt` 文件，进行增量追加/更新或全量替换，支持下载 CSV 模板与一键恢复默认目录。

## 目录结构

```text
.
├── app/
│   ├── catalog_manager.py  # 多格式知识库解析、合并与原子持久化
│   ├── llm.py              # 可选文本/视觉大模型调用、再优化与连通测试
│   ├── search.py           # 本地关键词/近义词检索与线程安全热更新索引
│   └── server.py           # Python 标准库 HTTP 服务与 API 路由
├── data/
│   ├── build_catalog.py    # Markdown 分类目录构建脚本
│   └── catalog.json        # 内置社会治理事件分类库（2024年事件类型库）
├── deploy/                 # systemd、Nginx、Dockerfile 与 Docker Compose 示例
├── static/                 # 无框架前端页面（HTML / CSS / JS）
└── tests/                  # 单元测试与 HTTP 接口集成测试
```

## 本地运行

```bash
python3 -m app.server
```

默认监听 <http://127.0.0.1:8080>。

如需在本地或服务端启用默认 AI 模型，可参考 `deploy/.env.example` 配置环境变量（`LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL` 及可选 `VISION_*`）。

## 运行测试

```bash
python3 -m unittest discover -s tests -v
```

## 部署

### 方式一：systemd + Python（推荐轻量方案）

1. 将仓库部署到服务器目录（如 `/opt/event-type-finder`），可选安装 `poppler-utils`、`python3-pypdf`、`python3-fitz` 以增强 PDF 表格提取能力。
2. 按需在 `/opt/event-type-finder/.env` 配置环境变量（参考 `deploy/.env.example`）。
3. 配置 `deploy/event-type-finder.service` 与 `deploy/nginx.conf`。

### 方式二：Docker Compose

```bash
cd deploy
docker compose up -d --build
```
