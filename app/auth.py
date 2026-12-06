"""Authentication, PBKDF2 password hashing, HMAC session cookies, and role checks."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import threading
import time
from dataclasses import dataclass, field
from http.cookies import SimpleCookie
from pathlib import Path

DEFAULT_USERS_PATH = Path(__file__).resolve().parent.parent / "data" / "users.json"
DEFAULT_SECRET_PATH = Path(__file__).resolve().parent.parent / "data" / ".auth_secret"
SESSION_COOKIE_NAME = "etf_session"
SESSION_TTL_SECONDS = 7 * 24 * 3600
VALID_ROLES = {"admin", "grid"}
VALID_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{2,32}$")
PBKDF2_ITERATIONS = 200_000


def hash_password(password: str, salt: bytes | None = None) -> str:
    """Hash a password with PBKDF2-HMAC-SHA256 using a random 16-byte salt."""
    if len(password) < 4:
        raise ValueError("密码长度至少为 4 位")
    raw_salt = salt if salt is not None else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), raw_salt, PBKDF2_ITERATIONS
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${raw_salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-SHA256 hash."""
    parts = stored_hash.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iterations = int(parts[1])
        salt = bytes.fromhex(parts[2])
        expected = bytes.fromhex(parts[3])
    except ValueError:
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual, expected)


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64u_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def load_or_create_secret(secret_path: Path = DEFAULT_SECRET_PATH) -> bytes:
    """Load HMAC signing secret from env or persisted secret file."""
    env_secret = os.environ.get("AUTH_SECRET", "").strip()
    if env_secret:
        return env_secret.encode("utf-8")
    if secret_path.is_file():
        saved = secret_path.read_text(encoding="utf-8").strip()
        if saved:
            return saved.encode("utf-8")
    generated = secrets.token_hex(32)
    secret_path.parent.mkdir(parents=True, exist_ok=True)
    secret_path.write_text(generated, encoding="utf-8")
    try:
        os.chmod(secret_path, 0o600)
    except OSError:
        pass
    return generated.encode("utf-8")


@dataclass
class AuthManager:
    """Thread-safe user credential store and HMAC-signed session cookie manager."""

    users_path: Path | None
    secret_path: Path = DEFAULT_SECRET_PATH
    secret: bytes = b""
    users_by_name: dict[str, dict] = field(default_factory=dict)
    _lock: threading.RLock = field(
        default_factory=threading.RLock, init=False, repr=False, compare=False
    )
    _failures: dict[str, list[float]] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )

    @property
    def enabled(self) -> bool:
        with self._lock:
            return bool(self.users_by_name)

    @classmethod
    def from_paths(
        cls,
        users_path: Path | None = None,
        secret_path: Path = DEFAULT_SECRET_PATH,
    ) -> "AuthManager":
        resolved_users = users_path
        if resolved_users is None:
            env_path = os.environ.get("AUTH_USERS_PATH", "").strip()
            resolved_users = Path(env_path) if env_path else DEFAULT_USERS_PATH

        users_by_name: dict[str, dict] = {}
        if resolved_users and resolved_users.is_file():
            payload = json.loads(resolved_users.read_text(encoding="utf-8"))
            for entry in payload.get("users", []):
                uname = str(entry.get("username", "")).strip()
                role = str(entry.get("role", "grid")).strip()
                pw_hash = str(entry.get("password_hash", "")).strip()
                if uname and role in VALID_ROLES and pw_hash:
                    users_by_name[uname] = {
                        "username": uname,
                        "display_name": str(entry.get("display_name", uname)).strip() or uname,
                        "role": role,
                        "password_hash": pw_hash,
                    }

        secret = load_or_create_secret(secret_path) if users_by_name else b""
        return cls(
            users_path=resolved_users,
            secret_path=secret_path,
            secret=secret,
            users_by_name=users_by_name,
        )

    def _check_rate_limit(self, client_ip: str) -> None:
        now = time.time()
        window = 300.0
        with self._lock:
            recent = [t for t in self._failures.get(client_ip, []) if now - t < window]
            self._failures[client_ip] = recent
            if len(recent) >= 10:
                raise PermissionError("登录失败次数过多，请 5 分钟后再试。")

    def _record_failure(self, client_ip: str) -> None:
        now = time.time()
        with self._lock:
            self._failures.setdefault(client_ip, []).append(now)

    def _clear_failures(self, client_ip: str) -> None:
        with self._lock:
            self._failures.pop(client_ip, None)

    def authenticate(self, username: str, password: str, client_ip: str = "local") -> dict | None:
        """Verify username and password, returning sanitized user dict or None."""
        self._check_rate_limit(client_ip)
        uname = username.strip()
        with self._lock:
            user = self.users_by_name.get(uname)
        if not user or not verify_password(password, user["password_hash"]):
            self._record_failure(client_ip)
            return None
        self._clear_failures(client_ip)
        return {
            "username": user["username"],
            "display_name": user["display_name"],
            "role": user["role"],
        }

    def change_password(self, username: str, old_password: str, new_password: str) -> None:
        """Verify old password and persist updated PBKDF2 hash atomically."""
        if not self.users_path:
            raise ValueError("未配置账号存储文件")
        with self._lock:
            user = self.users_by_name.get(username)
            if not user or not verify_password(old_password, user["password_hash"]):
                raise PermissionError("原密码不正确")
            new_hash = hash_password(new_password)
            updated_user = {**user, "password_hash": new_hash}
            self.users_by_name[username] = updated_user
            self._persist_locked()

    def list_users(self) -> list[dict]:
        """Return sanitized user metadata sorted with admins first, never exposing hashes."""
        with self._lock:
            items = [
                {
                    "username": u["username"],
                    "display_name": u["display_name"],
                    "role": u["role"],
                }
                for u in self.users_by_name.values()
            ]
        items.sort(key=lambda item: (0 if item["role"] == "admin" else 1, item["username"]))
        return items

    def create_user(self, username: str, role: str, password: str, display_name: str = "") -> dict:
        """Create a brand-new user account, rejecting duplicates or invalid fields."""
        uname = username.strip()
        if not VALID_USERNAME_RE.match(uname):
            raise ValueError("账号名需为 2-32 位字母、数字、点、下划线或连字符")
        if role not in VALID_ROLES:
            raise ValueError(f"角色仅支持 admin 或 grid，收到：{role}")
        if len(password) < 6:
            raise ValueError("初始密码至少需要 6 位")
        if not self.users_path:
            raise ValueError("未配置账号存储文件")
        pw_hash = hash_password(password)
        with self._lock:
            if uname in self.users_by_name:
                raise FileExistsError(f"账号「{uname}」已存在")
            record = {
                "username": uname,
                "display_name": display_name.strip() or ("管理员" if role == "admin" else "网格员"),
                "role": role,
                "password_hash": pw_hash,
            }
            self.users_by_name[uname] = record
            if not self.secret:
                self.secret = load_or_create_secret(self.secret_path)
            self._persist_locked()
        return {
            "username": record["username"],
            "display_name": record["display_name"],
            "role": record["role"],
        }

    def reset_user_password(self, username: str, new_password: str) -> dict:
        """Reset an existing user's password as an administrator."""
        uname = username.strip()
        if not uname:
            raise ValueError("用户名不能为空")
        if len(new_password) < 6:
            raise ValueError("新密码至少需要 6 位")
        if not self.users_path:
            raise ValueError("未配置账号存储文件")
        new_hash = hash_password(new_password)
        with self._lock:
            user = self.users_by_name.get(uname)
            if not user:
                raise KeyError(f"账号「{uname}」不存在")
            updated = {**user, "password_hash": new_hash}
            self.users_by_name[uname] = updated
            self._persist_locked()
        return {
            "username": updated["username"],
            "display_name": updated["display_name"],
            "role": updated["role"],
        }

    def delete_user(self, username: str, acting_username: str = "") -> None:
        """Delete a user account while preventing locking out the last admin."""
        uname = username.strip()
        if not uname:
            raise ValueError("用户名不能为空")
        if not self.users_path:
            raise ValueError("未配置账号存储文件")
        with self._lock:
            user = self.users_by_name.get(uname)
            if not user:
                raise KeyError(f"账号「{uname}」不存在")
            if acting_username and uname == acting_username:
                raise ValueError("不能删除当前正在登录的账号")
            if user["role"] == "admin":
                admin_count = sum(1 for u in self.users_by_name.values() if u["role"] == "admin")
                if admin_count <= 1:
                    raise ValueError("系统至少需要保留 1 个管理员账号")
            del self.users_by_name[uname]
            self._persist_locked()

    def set_user(self, username: str, role: str, password: str, display_name: str = "") -> None:
        """Create or update a user account in users.json atomically."""
        uname = username.strip()
        if not uname:
            raise ValueError("用户名不能为空")
        if role not in VALID_ROLES:
            raise ValueError(f"角色仅支持 admin 或 grid，收到：{role}")
        if not self.users_path:
            raise ValueError("未配置账号存储文件")
        pw_hash = hash_password(password)
        with self._lock:
            self.users_by_name[uname] = {
                "username": uname,
                "display_name": display_name.strip() or ("管理员" if role == "admin" else "网格员"),
                "role": role,
                "password_hash": pw_hash,
            }
            if not self.secret:
                self.secret = load_or_create_secret(self.secret_path)
            self._persist_locked()

    def _persist_locked(self) -> None:
        assert self.users_path is not None
        self.users_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.users_path.with_suffix(".json.tmp")
        payload = {"users": list(self.users_by_name.values())}
        tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_path, self.users_path)
        try:
            os.chmod(self.users_path, 0o600)
        except OSError:
            pass

    def create_session_token(self, user: dict, ttl_seconds: int = SESSION_TTL_SECONDS) -> str:
        """Create an HMAC-SHA256 signed stateless session token."""
        payload = {
            "u": user["username"],
            "r": user["role"],
            "d": user.get("display_name", user["username"]),
            "exp": int(time.time()) + ttl_seconds,
        }
        body = _b64u_encode(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        sig = hmac.new(self.secret, body.encode("ascii"), hashlib.sha256).hexdigest()
        return f"{body}.{sig}"

    def verify_session_token(self, token: str) -> dict | None:
        """Validate session token signature, expiry, and active user membership."""
        if not token or "." not in token or not self.secret:
            return None
        body, sig = token.split(".", 1)
        expected_sig = hmac.new(self.secret, body.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        try:
            payload = json.loads(_b64u_decode(body).decode("utf-8"))
        except Exception:
            return None
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        uname = str(payload.get("u", ""))
        with self._lock:
            user = self.users_by_name.get(uname)
        if not user:
            return None
        return {
            "username": user["username"],
            "display_name": user["display_name"],
            "role": user["role"],
        }

    def get_user_from_headers(self, cookie_header: str) -> dict | None:
        """Extract and verify session user from HTTP Cookie header."""
        if not self.enabled or not cookie_header:
            return None
        jar = SimpleCookie()
        try:
            jar.load(cookie_header)
        except Exception:
            return None
        morsel = jar.get(SESSION_COOKIE_NAME)
        if not morsel:
            return None
        return self.verify_session_token(morsel.value)


def _cli() -> None:
    if len(sys.argv) < 5 or sys.argv[1] != "set-user":
        print("Usage: python3 -m app.auth set-user <username> <admin|grid> <password> [display_name]")
        sys.exit(2)
    username, role, password = sys.argv[2], sys.argv[3], sys.argv[4]
    display_name = sys.argv[5] if len(sys.argv) > 5 else ""
    mgr = AuthManager.from_paths()
    mgr.set_user(username=username, role=role, password=password, display_name=display_name)
    print(f"Updated user '{username}' (role={role}) in {mgr.users_path}")


if __name__ == "__main__":
    _cli()
