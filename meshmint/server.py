"""Local HTTP server and JSON API for MeshMint. Standard library only."""

from __future__ import annotations

import base64
import binascii
import json
import sys
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import unquote, urlparse

from . import __version__
from .catalog import build_catalog
from .formats import SUPPORTED_FORMATS, export_mesh
from .imaging import HAS_PILLOW, ImageInputError, ImagingUnavailableError
from .mesh import build_report, mesh_payload
from .prompt import MAX_PROMPT_LENGTH, generate_text, validate_seed
from .relief import ReliefParams, generate_relief

WEB_DIR = Path(__file__).resolve().parent / "web"
MAX_JSON_BYTES = 64 * 1024
MAX_IMAGE_BYTES = 12 * 1024 * 1024
# base64 expands raw bytes by 4/3; leave generous room for JSON and data URLs.
MAX_RELIEF_BODY_BYTES = 24 * 1024 * 1024

_CATALOG = build_catalog()

_MIME_BY_SUFFIX = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".txt": "text/plain; charset=utf-8",
}
_CSP = (
    "default-src 'self'; img-src 'self' data: blob:; "
    "style-src 'self' 'unsafe-inline'; script-src 'self'; "
    "connect-src 'self'; font-src 'self'; object-src 'none'; "
    "base-uri 'none'; frame-ancestors 'none'"
)


class HttpError(Exception):
    def __init__(self, status: int, message: str, code: str = "bad_request") -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.code = code


def decode_image_payload(payload: Mapping[str, Any]) -> bytes:
    """Decode ``image_base64`` (raw base64 or a data: URL) with size limits."""

    value = payload.get("image_base64")
    if not isinstance(value, str) or not value.strip():
        raise ValueError("缺少 image_base64 图片数据。")
    if value.startswith("data:"):
        _, sep, rest = value.partition(",")
        if not sep:
            raise ValueError("图片 data URL 格式无效。")
        value = rest
    compact = "".join(value.split())
    # Reject before decoding so a huge payload cannot allocate freely.
    if len(compact) > ((MAX_IMAGE_BYTES + 2) // 3) * 4 + 16:
        raise ValueError("图片过大：最大 12 MB。")
    try:
        raw = base64.b64decode(compact, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("图片数据不是有效的 Base64。") from exc
    if not raw:
        raise ValueError("图片内容为空。")
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValueError("图片过大：最大 12 MB。")
    return raw


def text_from_payload(payload: Mapping[str, Any]) -> tuple[Any, dict[str, Any], dict[str, Any]]:
    prompt = payload.get("prompt")
    if not isinstance(prompt, str):
        raise ValueError("prompt 必须是字符串。")
    seed = payload.get("seed", 0)
    validate_seed(seed)
    family = payload.get("family")
    if family is not None and not isinstance(family, str):
        raise ValueError("family 必须是字符串或 auto。")
    overrides = payload.get("params")
    if overrides is not None and not isinstance(overrides, Mapping):
        raise ValueError("params 必须是对象。")
    return generate_text(prompt, seed=seed, family=family, overrides=overrides)


def relief_from_payload(payload: Mapping[str, Any]) -> tuple[Any, dict[str, Any], dict[str, Any]]:
    params = ReliefParams.from_dict(payload.get("params"))
    image_bytes = decode_image_payload(payload)
    mesh, design = generate_relief(image_bytes, params)
    report = build_report(mesh, thickness_mm=mesh.meta.get("min_thickness_mm"))
    design["filename_base"] = f"meshmint-relief-{params.max_grid}-{params.mode}"
    return mesh, design, report


class MeshMintHandler(BaseHTTPRequestHandler):
    server_version = "MeshMint/" + __version__
    protocol_version = "HTTP/1.1"

    # Keep test output clean: the test server sets ``quiet``.
    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        if getattr(self.server, "quiet", False):
            return
        sys.stderr.write("[MeshMint] %s %s\n" % (self.address_string(), fmt % args))

    # -- response helpers -------------------------------------------------
    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        *,
        cache: str = "no-store",
        extra_headers: Mapping[str, str] | None = None,
        close: bool = False,
        send_body: bool = True,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        if close:
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        if send_body and self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                self.close_connection = True

    def _send_json(self, status: int, data: Any, *, send_body: bool = True) -> None:
        body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8", send_body=send_body)

    def _send_api_error(self, status: int, message: str, code: str, *, send_body: bool = True) -> None:
        self._send_json(
            status,
            {"ok": False, "error": {"code": code, "message": message}},
            send_body=send_body,
        )

    def _read_json(self, max_bytes: int) -> dict[str, Any]:
        ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if ctype != "application/json":
            # The body (if any) is left unread, so this connection must not be
            # reused: leftover bytes would be parsed as the next request line.
            self.close_connection = True
            raise HttpError(415, "请求 Content-Type 必须是 application/json。", "unsupported_media_type")
        length_header = self.headers.get("Content-Length")
        if length_header is None:
            self.close_connection = True
            raise HttpError(411, "请求缺少 Content-Length。", "length_required")
        try:
            length = int(length_header)
        except ValueError as exc:
            self.close_connection = True
            raise HttpError(400, "Content-Length 无效。") from exc
        if length < 0:
            self.close_connection = True
            raise HttpError(400, "Content-Length 无效。")
        if length > max_bytes:
            self.close_connection = True
            raise HttpError(413, "请求体过大。", "payload_too_large")
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise HttpError(400, "请求体不完整。")
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HttpError(400, "请求体不是有效的 JSON。") from exc
        if not isinstance(data, dict):
            raise HttpError(400, "请求体必须是 JSON 对象。")
        return data

    # -- routing ----------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        self._handle_get(send_body=True)

    def do_HEAD(self) -> None:  # noqa: N802
        self._handle_get(send_body=False)

    def _handle_get(self, *, send_body: bool) -> None:
        path = unquote(urlparse(self.path).path)
        try:
            if path == "/api/health":
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "name": "MeshMint",
                        "version": __version__,
                        "pillow": HAS_PILLOW,
                        "formats": list(SUPPORTED_FORMATS),
                        "max_upload_mb": MAX_IMAGE_BYTES // (1024 * 1024),
                        "max_prompt_length": MAX_PROMPT_LENGTH,
                    },
                    send_body=send_body,
                )
                return
            if path == "/api/catalog":
                self._send_json(200, _CATALOG, send_body=send_body)
                return
            if path.startswith("/api/"):
                self._send_api_error(404, "接口不存在。", "not_found", send_body=send_body)
                return
            self._serve_static(path, send_body=send_body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        except Exception:
            traceback.print_exc()
            if path.startswith("/api/"):
                self._send_api_error(500, "服务器内部错误。", "internal_error", send_body=send_body)
            else:
                self._send_bytes(500, b"Internal Server Error\n", "text/plain; charset=utf-8", send_body=send_body)

    def _serve_static(self, path: str, *, send_body: bool) -> None:
        if path in ("/", "/index.html"):
            rel = "index.html"
        elif path.startswith("/static/"):
            rel = path[len("/static/"):]
        else:
            self._send_bytes(404, "Not found\n".encode("utf-8"), "text/plain; charset=utf-8", send_body=send_body)
            return
        if not rel or rel.startswith("/") or "\\" in rel or "\x00" in rel:
            self._send_bytes(404, "Not found\n".encode("utf-8"), "text/plain; charset=utf-8", send_body=send_body)
            return
        try:
            target = (WEB_DIR / rel).resolve()
            target.relative_to(WEB_DIR)
        except (OSError, ValueError):
            self._send_bytes(404, "Not found\n".encode("utf-8"), "text/plain; charset=utf-8", send_body=send_body)
            return
        if not target.is_file():
            self._send_bytes(404, "Not found\n".encode("utf-8"), "text/plain; charset=utf-8", send_body=send_body)
            return
        try:
            data = target.read_bytes()
        except OSError:
            self._send_bytes(404, "Not found\n".encode("utf-8"), "text/plain; charset=utf-8", send_body=send_body)
            return
        suffix = target.suffix.lower()
        ctype = _MIME_BY_SUFFIX.get(suffix, "application/octet-stream")
        extra = {"Content-Security-Policy": _CSP} if suffix == ".html" else None
        cache = "no-cache" if suffix in (".html", ".js", ".css") else "public, max-age=300"
        self._send_bytes(200, data, ctype, cache=cache, extra_headers=extra, send_body=send_body)

    def do_POST(self) -> None:  # noqa: N802
        path = unquote(urlparse(self.path).path)
        try:
            if path == "/api/generate":
                payload = self._read_json(MAX_JSON_BYTES)
                mesh, design, report = text_from_payload(payload)
                self._send_json(
                    200,
                    {"ok": True, "design": design, "report": report, "mesh": mesh_payload(mesh)},
                )
                return
            if path == "/api/relief":
                payload = self._read_json(MAX_RELIEF_BODY_BYTES)
                mesh, design, report = relief_from_payload(payload)
                self._send_json(
                    200,
                    {"ok": True, "design": design, "report": report, "mesh": mesh_payload(mesh)},
                )
                return
            if path == "/api/export":
                payload = self._read_json(MAX_RELIEF_BODY_BYTES)
                self._handle_export(payload)
                return
            self._send_api_error(404, "接口不存在。", "not_found")
        except HttpError as exc:
            self._send_api_error(exc.status, exc.message, exc.code)
        except ImagingUnavailableError as exc:
            self._send_api_error(503, str(exc), "dependency_missing")
        except ImageInputError as exc:
            self._send_api_error(400, str(exc), "invalid_image")
        except ValueError as exc:
            self._send_api_error(400, str(exc), "invalid_input")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        except Exception:
            traceback.print_exc()
            self._send_api_error(500, "服务器内部错误。", "internal_error")

    def _handle_export(self, payload: Mapping[str, Any]) -> None:
        kind = payload.get("kind", "text")
        fmt = payload.get("format", "stl")
        if not isinstance(fmt, str):
            raise ValueError("format 必须是 stl / obj / glb。")
        if kind == "text":
            mesh, design, _ = text_from_payload(payload)
        elif kind == "relief":
            mesh, design, _ = relief_from_payload(payload)
        else:
            raise ValueError("kind 必须是 text 或 relief。")
        data, mime, extension = export_mesh(mesh, fmt)
        filename = f"{design['filename_base']}.{extension}"
        headers = {
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-MeshMint-Filename": filename,
            "X-MeshMint-Triangles": str(len(mesh.faces)),
        }
        self._send_bytes(200, data, mime, cache="no-store", extra_headers=headers)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._send_bytes(204, b"", "text/plain; charset=utf-8", extra_headers={"Allow": "GET, POST, HEAD, OPTIONS"})


class MeshMintHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    quiet: bool = False


def build_server(host: str = "127.0.0.1", port: int = 0, *, quiet: bool = False) -> MeshMintHTTPServer:
    """Create (but do not start) a local MeshMint HTTP server."""

    httpd = MeshMintHTTPServer((host, port), MeshMintHandler)
    httpd.quiet = quiet
    return httpd


def _loopback_host(host: str) -> bool:
    return host in ("127.0.0.1", "localhost", "::1")


def serve(host: str = "127.0.0.1", port: int = 8765, *, open_browser: bool = True) -> None:
    """Run the local studio. If the default port is busy, try the next ten."""

    if not isinstance(port, int) or isinstance(port, bool) or not 0 <= port <= 65535:
        raise ValueError("端口应在 0–65535 之间。")
    candidates = range(8765, 8776) if port == 8765 else [port]
    httpd: MeshMintHTTPServer | None = None
    for candidate in candidates:
        try:
            httpd = build_server(host, candidate)
            break
        except OSError:
            continue
    if httpd is None:
        raise ValueError(f"端口 {port} 被占用，无法启动 MeshMint。可用 --port 指定其他端口。")
    actual_port = httpd.server_address[1]
    connect_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    url_host = f"[{connect_host}]" if ":" in connect_host else connect_host
    url = f"http://{url_host}:{actual_port}/"

    print("", flush=True)
    print("  MeshMint / 本地 3D 模型生成器", flush=True)
    print(f"  → 打开 {url}", flush=True)
    print("  → 仅监听本机；按 Ctrl+C 停止服务。", flush=True)
    if not _loopback_host(host):
        print("  ! 注意：当前监听地址不是回环地址，同一网络中的设备可能访问此服务。", flush=True)
    print("", flush=True)
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        httpd.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        print("\nMeshMint 已停止。", flush=True)
    finally:
        httpd.server_close()


__all__ = [
    "WEB_DIR",
    "MeshMintHandler",
    "MeshMintHTTPServer",
    "build_server",
    "serve",
    "decode_image_payload",
    "text_from_payload",
    "relief_from_payload",
]
