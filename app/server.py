#!/usr/bin/env python3
"""Lightweight standard-library HTTP server for the governance event-type lookup web app."""

from __future__ import annotations

import base64
import binascii
import json
import mimetypes
import os
import re
import threading
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from app.auth import DEFAULT_SECRET_PATH, SESSION_COOKIE_NAME, SESSION_TTL_SECONDS, AuthManager
from app.catalog_manager import apply_catalog_upload, save_catalog_atomic
from app.llm import LLMConfig, classify_event, optimize_event_description, test_model_connection
from app.search import DEFAULT_CATALOG_PATH, SearchIndex, search_items

ROOT_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT_DIR / "static"
ALLOWED_APP_ORIGIN_RE = re.compile(
    r"^(?:https?://(?:localhost|127\.0\.0\.1)(?::\d+)?|capacitor://localhost|tauri://localhost|https?://tauri\.localhost)$",
    re.IGNORECASE,
)


class EventFinderHandler(BaseHTTPRequestHandler):
    """HTTP request handler serving static UI assets and JSON search/classify APIs."""

    server_version = "EventTypeFinder/1.0"

    def __init__(
        self,
        *args,
        index: SearchIndex,
        catalog_path: Path,
        default_catalog_path: Path,
        catalog_lock: threading.Lock,
        auth_manager: AuthManager,
        llm_config: LLMConfig,
        vision_config: LLMConfig,
        **kwargs,
    ):
        self.index = index
        self.catalog_path = catalog_path
        self.default_catalog_path = default_catalog_path
        self.catalog_lock = catalog_lock
        self.auth_manager = auth_manager
        self.llm_config = llm_config
        self.vision_config = vision_config
        super().__init__(*args, **kwargs)

    def log_message(self, format: str, *args) -> None:
        # Keep stdout clean in tests and configurable in production
        if os.environ.get("QUIET_LOGS") != "1":
            super().log_message(format, *args)

    def _cors_headers(self) -> list[tuple[str, str]]:
        origin = self.headers.get("Origin", "").strip()
        if not origin or not ALLOWED_APP_ORIGIN_RE.match(origin):
            return []
        return [
            ("Access-Control-Allow-Origin", origin),
            ("Access-Control-Allow-Credentials", "true"),
            ("Access-Control-Allow-Headers", "Content-Type, Authorization"),
            ("Access-Control-Allow-Methods", "GET, POST, OPTIONS"),
            ("Vary", "Origin"),
        ]

    def _send_json(
        self,
        status: int,
        payload: dict,
        extra_headers: list[tuple[str, str]] | None = None,
    ) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        for key, value in self._cors_headers():
            self.send_header(key, value)
        for key, value in extra_headers or []:
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Content-Length", "0")
        for key, value in self._cors_headers():
            self.send_header(key, value)
        self.send_header("Access-Control-Max-Age", "86400")
        self.end_headers()

    def _current_user(self) -> dict | None:
        auth_header = self.headers.get("Authorization", "").strip()
        if auth_header.lower().startswith("bearer ") and self.auth_manager.enabled:
            bearer_token = auth_header[7:].strip()
            user = self.auth_manager.verify_session_token(bearer_token)
            if user is not None:
                return user
        return self.auth_manager.get_user_from_headers(self.headers.get("Cookie", ""))

    def _require_auth(self, required_role: str | None = None) -> dict | None:
        if not self.auth_manager.enabled:
            return {"username": "anonymous", "display_name": "访客", "role": "admin"}
        user = self._current_user()
        if user is None:
            self._send_json(
                HTTPStatus.UNAUTHORIZED,
                {"error": "请先登录后再使用", "code": "AUTH_REQUIRED"},
            )
            return None
        if required_role and user["role"] != required_role:
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"error": "权限不足，仅管理员可执行此操作", "code": "FORBIDDEN"},
            )
            return None
        return user

    def _session_cookie_header(self, token: str, max_age: int) -> tuple[str, str]:
        secure = "; Secure" if self.headers.get("X-Forwarded-Proto", "").lower() == "https" else ""
        return (
            "Set-Cookie",
            f"{SESSION_COOKIE_NAME}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={max_age}{secure}",
        )

    def _client_ip(self) -> str:
        forwarded = self.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        return forwarded or self.client_address[0]

    def _send_file(self, path: Path) -> None:
        if not path.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return
        ctype, _ = mimetypes.guess_type(str(path))
        data = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        route = parsed.path
        qs = parse_qs(parsed.query)

        if route == "/" or route == "/index.html":
            self._send_file(STATIC_DIR / "index.html")
            return

        if route.startswith("/static/"):
            rel = route[len("/static/") :]
            target = (STATIC_DIR / rel).resolve()
            if not str(target).startswith(str(STATIC_DIR.resolve())):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Forbidden"})
                return
            self._send_file(target)
            return

        if route == "/api/auth/me":
            user = self._current_user()
            self._send_json(
                HTTPStatus.OK,
                {
                    "auth_required": self.auth_manager.enabled,
                    "authenticated": bool(user) if self.auth_manager.enabled else True,
                    "user": user,
                },
            )
            return

        if route == "/api/auth/users":
            if self._require_auth(required_role="admin") is None:
                return
            if not self.auth_manager.enabled:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "当前未启用账号认证模式"})
                return
            self._send_json(HTTPStatus.OK, {"users": self.auth_manager.list_users()})
            return

        if route == "/api/health":
            auth_required = self.auth_manager.enabled
            user = self._current_user()
            if auth_required and not user:
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "status": "ok",
                        "auth_required": True,
                        "authenticated": False,
                        "user": None,
                    },
                )
                return
            catalog, _, _ = self.index.snapshot()
            self._send_json(
                HTTPStatus.OK,
                {
                    "status": "ok",
                    "auth_required": auth_required,
                    "authenticated": True,
                    "user": user,
                    "catalog_title": catalog.get("title", ""),
                    "catalog_source": catalog.get("source", ""),
                    "total_items": catalog["total_items"],
                    "l1_count": len(catalog["l1_categories"]),
                    "has_backup": self.default_catalog_path.is_file(),
                    "llm_enabled": self.llm_config.enabled,
                    "llm_model": self.llm_config.model if self.llm_config.enabled else "",
                    "vision_enabled": self.vision_config.enabled,
                    "vision_model": self.vision_config.model if self.vision_config.enabled else "",
                },
            )
            return

        if route == "/api/catalog":
            if self._require_auth() is None:
                return
            catalog, _, _ = self.index.snapshot()
            self._send_json(HTTPStatus.OK, catalog)
            return

        if route == "/api/search":
            if self._require_auth() is None:
                return
            q = qs.get("q", [""])[0]
            sector = qs.get("sector", [""])[0]
            l1_code = qs.get("l1", [""])[0]
            try:
                limit = max(1, min(100, int(qs.get("limit", ["30"])[0])))
            except ValueError:
                limit = 30
            results = search_items(
                self.index, query=q, sector=sector, l1_code=l1_code, limit=limit
            )
            self._send_json(
                HTTPStatus.OK,
                {"query": q, "count": len(results), "results": results},
            )
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown endpoint"})

    def _read_json_body(self) -> dict | None:
        """Read and parse a size-bounded JSON request body; send error response if invalid."""
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid Content-Length"})
            return None
        if length > 9 * 1024 * 1024:
            self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "Payload too large"})
            return None

        raw_body = self.rfile.read(length) if length > 0 else b"{}"
        try:
            return json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON"})
            return None

    def _handle_catalog_upload(self, body: dict) -> None:
        filename = str(body.get("filename", "")).strip()
        content_b64 = str(body.get("content_base64", "")).strip()
        mode = str(body.get("mode", "merge")).strip()
        source = str(body.get("source", "")).strip()
        if not filename or not content_b64:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "请提供上传文件名和文件内容"})
            return
        try:
            raw_bytes = base64.b64decode(content_b64, validate=True)
        except (binascii.Error, ValueError):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "文件编码内容无效"})
            return
        if len(raw_bytes) > 6 * 1024 * 1024:
            self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "知识库文件超过 6MB 限制"})
            return

        with self.catalog_lock:
            current_catalog, _, _ = self.index.snapshot()
            try:
                eff_llm_cfg = LLMConfig.from_override(self.llm_config, body.get("llm_config"))
                new_catalog, stats = apply_catalog_upload(
                    current_catalog,
                    filename=filename,
                    raw_bytes=raw_bytes,
                    mode=mode,
                    source=source,
                    llm_config=eff_llm_cfg,
                )
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            if self.catalog_path.is_file() and not self.default_catalog_path.is_file():
                save_catalog_atomic(self.default_catalog_path, current_catalog)
            save_catalog_atomic(self.catalog_path, new_catalog)
            self.index.replace_catalog(new_catalog)

        self._send_json(
            HTTPStatus.OK,
            {
                "status": "ok",
                "stats": stats,
                "total_items": new_catalog["total_items"],
                "l1_count": len(new_catalog["l1_categories"]),
                "catalog_source": new_catalog["source"],
            },
        )

    def _handle_catalog_reset(self) -> None:
        with self.catalog_lock:
            if not self.default_catalog_path.is_file():
                current_catalog, _, _ = self.index.snapshot()
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "status": "ok",
                        "message": "当前已是初始默认知识库。",
                        "total_items": current_catalog["total_items"],
                        "l1_count": len(current_catalog["l1_categories"]),
                        "catalog_source": current_catalog.get("source", ""),
                    },
                )
                return
            default_catalog = json.loads(self.default_catalog_path.read_text(encoding="utf-8"))
            save_catalog_atomic(self.catalog_path, default_catalog)
            self.index.replace_catalog(default_catalog)

        self._send_json(
            HTTPStatus.OK,
            {
                "status": "ok",
                "message": "已恢复默认知识库。",
                "total_items": default_catalog["total_items"],
                "l1_count": len(default_catalog["l1_categories"]),
                "catalog_source": default_catalog.get("source", ""),
            },
        )

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        valid_routes = (
            "/api/auth/login",
            "/api/auth/logout",
            "/api/auth/change-password",
            "/api/auth/users",
            "/api/auth/users/reset-password",
            "/api/auth/users/delete",
            "/api/classify",
            "/api/optimize",
            "/api/model-test",
            "/api/catalog/upload",
            "/api/catalog/reset",
        )
        if parsed.path not in valid_routes:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown endpoint"})
            return

        body = self._read_json_body()
        if body is None:
            return

        if parsed.path == "/api/auth/login":
            if not self.auth_manager.enabled:
                self._send_json(
                    HTTPStatus.OK,
                    {"status": "ok", "user": {"username": "anonymous", "display_name": "访客", "role": "admin"}},
                )
                return
            username = str(body.get("username", "")).strip()
            password = str(body.get("password", ""))
            try:
                user = self.auth_manager.authenticate(username, password, client_ip=self._client_ip())
            except PermissionError as exc:
                self._send_json(HTTPStatus.TOO_MANY_REQUESTS, {"error": str(exc)})
                return
            if user is None:
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "账号或密码错误"})
                return
            token = self.auth_manager.create_session_token(user)
            resp_payload = {"status": "ok", "user": user}
            if bool(body.get("include_token")):
                resp_payload["token"] = token
            self._send_json(
                HTTPStatus.OK,
                resp_payload,
                extra_headers=[self._session_cookie_header(token, SESSION_TTL_SECONDS)],
            )
            return

        if parsed.path == "/api/auth/logout":
            self._send_json(
                HTTPStatus.OK,
                {"status": "ok"},
                extra_headers=[self._session_cookie_header("", 0)],
            )
            return

        if parsed.path == "/api/auth/change-password":
            user = self._require_auth()
            if user is None:
                return
            if not self.auth_manager.enabled:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "当前未启用账号认证模式"})
                return
            old_pw = str(body.get("old_password", ""))
            new_pw = str(body.get("new_password", ""))
            try:
                self.auth_manager.change_password(user["username"], old_pw, new_pw)
            except PermissionError as exc:
                self._send_json(HTTPStatus.FORBIDDEN, {"error": str(exc)})
                return
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self._send_json(HTTPStatus.OK, {"status": "ok", "message": "密码已修改成功"})
            return

        if parsed.path == "/api/auth/users":
            if self._require_auth(required_role="admin") is None:
                return
            if not self.auth_manager.enabled:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "当前未启用账号认证模式"})
                return
            username = str(body.get("username", "")).strip()
            role = str(body.get("role", "grid")).strip()
            password = str(body.get("password", ""))
            display_name = str(body.get("display_name", "")).strip()
            try:
                created = self.auth_manager.create_user(
                    username=username,
                    role=role,
                    password=password,
                    display_name=display_name,
                )
            except FileExistsError as exc:
                self._send_json(HTTPStatus.CONFLICT, {"error": str(exc)})
                return
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self._send_json(
                HTTPStatus.CREATED,
                {
                    "status": "ok",
                    "message": f"已新增账号「{created['username']}」",
                    "user": created,
                    "users": self.auth_manager.list_users(),
                },
            )
            return

        if parsed.path == "/api/auth/users/reset-password":
            if self._require_auth(required_role="admin") is None:
                return
            if not self.auth_manager.enabled:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "当前未启用账号认证模式"})
                return
            username = str(body.get("username", "")).strip()
            new_password = str(body.get("new_password", ""))
            try:
                updated = self.auth_manager.reset_user_password(username, new_password)
            except KeyError as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
                return
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self._send_json(
                HTTPStatus.OK,
                {
                    "status": "ok",
                    "message": f"已重设账号「{updated['username']}」的密码",
                    "users": self.auth_manager.list_users(),
                },
            )
            return

        if parsed.path == "/api/auth/users/delete":
            acting_user = self._require_auth(required_role="admin")
            if acting_user is None:
                return
            if not self.auth_manager.enabled:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "当前未启用账号认证模式"})
                return
            username = str(body.get("username", "")).strip()
            try:
                self.auth_manager.delete_user(username, acting_username=acting_user["username"])
            except KeyError as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
                return
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self._send_json(
                HTTPStatus.OK,
                {
                    "status": "ok",
                    "message": f"已删除账号「{username}」",
                    "users": self.auth_manager.list_users(),
                },
            )
            return

        if parsed.path == "/api/catalog/upload":
            if self._require_auth(required_role="admin") is None:
                return
            self._handle_catalog_upload(body)
            return

        if parsed.path == "/api/catalog/reset":
            if self._require_auth(required_role="admin") is None:
                return
            self._handle_catalog_reset()
            return

        if self._require_auth() is None:
            return

        if parsed.path == "/api/model-test":
            role = str(body.get("role", "text")).strip()
            base_cfg = self.vision_config if role == "vision" else self.llm_config
            try:
                eff_cfg = LLMConfig.from_override(base_cfg, body.get("config"))
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                return
            self._send_json(HTTPStatus.OK, test_model_connection(eff_cfg, role=role))
            return

        try:
            eff_llm_cfg = LLMConfig.from_override(self.llm_config, body.get("llm_config"))
            eff_vision_cfg = LLMConfig.from_override(self.vision_config, body.get("vision_config"))
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        query = str(body.get("query", ""))
        selected_id = str(body.get("selected_id", ""))
        use_llm = bool(body.get("use_llm", True))

        if parsed.path == "/api/optimize":
            resp = optimize_event_description(
                self.index,
                query=query,
                current_text=str(body.get("current_text", "")),
                instruction=str(body.get("instruction", "")),
                selected_id=selected_id,
                use_llm=use_llm,
                config=eff_llm_cfg,
            )
            self._send_json(HTTPStatus.OK, resp)
            return

        image_data_url = str(body.get("image_data_url", ""))
        sector = str(body.get("sector", ""))
        l1_code = str(body.get("l1", ""))
        try:
            limit = max(1, min(50, int(body.get("limit", 12))))
        except (TypeError, ValueError):
            limit = 12

        try:
            resp = classify_event(
                self.index,
                query=query,
                sector=sector,
                l1_code=l1_code,
                use_llm=use_llm,
                limit=limit,
                image_data_url=image_data_url,
                selected_id=selected_id,
                config=eff_llm_cfg,
                vision_config=eff_vision_cfg,
            )
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        self._send_json(HTTPStatus.OK, resp)


def create_server(
    host: str = "0.0.0.0",
    port: int = 8080,
    catalog_path: Path | None = None,
    users_path: Path | None = None,
) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer instance."""
    resolved_catalog = catalog_path or DEFAULT_CATALOG_PATH
    default_catalog = resolved_catalog.with_name(f"{resolved_catalog.stem}.default{resolved_catalog.suffix}")
    secret_path = (users_path.parent / ".auth_secret") if users_path else DEFAULT_SECRET_PATH
    index = SearchIndex.from_file(resolved_catalog)
    auth_manager = AuthManager.from_paths(users_path=users_path, secret_path=secret_path)
    llm_config = LLMConfig.from_env()
    vision_config = LLMConfig.vision_from_env()
    handler = partial(
        EventFinderHandler,
        index=index,
        catalog_path=resolved_catalog,
        default_catalog_path=default_catalog,
        catalog_lock=threading.Lock(),
        auth_manager=auth_manager,
        llm_config=llm_config,
        vision_config=vision_config,
    )
    return ThreadingHTTPServer((host, port), handler)


def main() -> None:
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8080"))
    server = create_server(host=host, port=port)
    print(f"Event Type Finder listening on http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
