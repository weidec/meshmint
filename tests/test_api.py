"""HTTP API, CLI and static web-asset checks against a real local server."""

from __future__ import annotations

import base64
import contextlib
import http.client
import io
import json
import re
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from meshmint import __version__  # noqa: E402
from meshmint.cli import main as cli_main  # noqa: E402
from meshmint.families import FAMILY_ORDER  # noqa: E402
from meshmint.formats import MIME_TYPES, export_mesh  # noqa: E402
from meshmint.imaging import HAS_PILLOW  # noqa: E402
from meshmint.prompt import generate_text  # noqa: E402
from meshmint.server import build_server  # noqa: E402

DEMO = ROOT / "meshmint" / "web" / "demo-relief.png"
WEB = ROOT / "meshmint" / "web"

TEXT_PAYLOAD = {
    "prompt": "扭转花瓶，螺旋棱线，高约 130 mm",
    "seed": 7,
    "family": "twisted_vase",
}


class LocalServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.httpd = build_server("127.0.0.1", 0, quiet=True)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(
            target=cls.httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=5)

    def raw(self, method: str, path: str, body: bytes | None = None, headers: dict | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            data = resp.read()
            return resp.status, dict(resp.getheaders()), data
        finally:
            conn.close()

    def get(self, path: str):
        return self.raw("GET", path)

    def post(self, path: str, payload, content_type: str = "application/json"):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if not isinstance(payload, (bytes, bytearray)) else bytes(payload)
        return self.raw("POST", path, body, {"Content-Type": content_type, "Content-Length": str(len(body))})

    def post_json(self, path: str, payload):
        status, headers, data = self.post(path, payload)
        return status, headers, json.loads(data.decode("utf-8"))

    def assert_error(self, status: int, headers: dict, data: bytes, expected_status: int, code: str | None = None):
        self.assertEqual(status, expected_status)
        self.assertIn("application/json", headers.get("Content-Type", ""))
        parsed = json.loads(data.decode("utf-8"))
        self.assertFalse(parsed["ok"])
        self.assertEqual(parsed["error"]["code"], code or parsed["error"]["code"])
        self.assertTrue(parsed["error"]["message"])
        return parsed["error"]


class HealthCatalogTests(LocalServer):
    def test_health(self) -> None:
        status, headers, data = self.get("/api/health")
        self.assertEqual(status, 200)
        self.assertIn("application/json", headers["Content-Type"])
        info = json.loads(data)
        self.assertEqual(info["name"], "MeshMint")
        self.assertEqual(info["version"], __version__)
        self.assertEqual(info["formats"], ["stl", "obj", "glb"])
        self.assertEqual(info["max_upload_mb"], 12)
        self.assertEqual(info["max_prompt_length"], 500)
        self.assertEqual(info["pillow"], HAS_PILLOW)
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(headers.get("Cache-Control"), "no-store")

    def test_catalog(self) -> None:
        status, _, data = self.get("/api/catalog")
        self.assertEqual(status, 200)
        catalog = json.loads(data)
        self.assertEqual([f["id"] for f in catalog["families"]], FAMILY_ORDER)
        self.assertEqual(len(catalog["examples"]), 6)
        self.assertEqual({e["family_hint"] for e in catalog["examples"]}, set(FAMILY_ORDER))
        for family in catalog["families"]:
            self.assertTrue(family["name"] and family["description"] and family["tagline"])
            self.assertEqual(set(family["defaults"]), {"size_mm", "detail", "ribs", "twist", "wall_mm"})
        self.assertEqual(set(catalog["text_limits"]), {"size_mm", "detail", "ribs", "twist", "wall_mm"})
        self.assertEqual([m["id"] for m in catalog["relief"]["modes"]], ["blend", "luminance", "edges"])
        self.assertEqual(catalog["relief"]["defaults"]["mode"], "blend")
        self.assertEqual(catalog["relief"]["demo"], "demo-relief.png")
        self.assertEqual(set(catalog["relief"]["limits"]), {"width_mm", "depth_mm", "base_mm", "max_grid"})

    def test_static_index_and_head(self) -> None:
        status, headers, body = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers["Content-Type"])
        self.assertIn("charset=utf-8", headers["Content-Type"].lower())
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
        self.assertIn("script-src 'self'", headers["Content-Security-Policy"])
        html = body.decode("utf-8")
        self.assertIn('lang="zh-CN"', html)
        self.assertIn("本地 3D 模型生成器", html)
        self.assertIn("/static/app.js", html)
        self.assertIn("/static/styles.css", html)
        self.assertIn("文本 → 3D", html)
        self.assertIn("图片 → 浮雕", html)
        status, head_headers, head_body = self.raw("HEAD", "/")
        self.assertEqual(status, 200)
        self.assertEqual(head_body, b"")
        self.assertEqual(int(head_headers["Content-Length"]), len(body))

    def test_static_assets(self) -> None:
        status, headers, js = self.get("/static/app.js")
        self.assertEqual(status, 200)
        self.assertIn("javascript", headers["Content-Type"])
        text = js.decode("utf-8")
        for needle in ("/api/generate", "/api/relief", "/api/export", 'getContext("webgl"', "pointerdown", "wheel"):
            self.assertIn(needle, text)
        status, headers, css = self.get("/static/styles.css")
        self.assertEqual(status, 200)
        self.assertIn("text/css", headers["Content-Type"])
        self.assertIn("@media", css.decode("utf-8"))
        status, headers, png = self.get("/static/demo-relief.png")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "image/png")
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        status, headers, icon = self.get("/static/favicon.svg")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "image/svg+xml")
        self.assertIn(b"<svg", icon)

    def test_static_traversal_and_unknown_routes(self) -> None:
        for path in ("/static/../server.py", "/static/%2e%2e/server.py", "/static/..%2fserver.py", "/static/%00x", "/nope.html"):
            with self.subTest(path=path):
                status, _, _ = self.get(path)
                self.assertEqual(status, 404)
        status, headers, data = self.get("/api/does-not-exist")
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(data)["error"]["code"], "not_found")
        self.assertIn("application/json", headers["Content-Type"])

    def test_csp_and_security_headers_present(self) -> None:
        status, headers, _ = self.get("/")
        self.assertEqual(status, 200)
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertEqual(headers["Referrer-Policy"], "no-referrer")
        self.assertIn("img-src 'self' data: blob:", headers["Content-Security-Policy"])

    def test_options(self) -> None:
        status, headers, body = self.raw("OPTIONS", "/api/generate")
        self.assertEqual(status, 204)
        self.assertEqual(body, b"")
        self.assertIn("POST", headers["Allow"])


class GenerateApiTests(LocalServer):
    def test_generate_success_and_mesh_shape(self) -> None:
        status, headers, data = self.post_json("/api/generate", TEXT_PAYLOAD)
        self.assertEqual(status, 200, data)
        self.assertIn("application/json", headers["Content-Type"])
        self.assertTrue(data["ok"])
        design, report, mesh = data["design"], data["report"], data["mesh"]
        self.assertEqual(design["kind"], "text")
        self.assertEqual(design["family"], "twisted_vase")
        self.assertEqual(design["seed"], 7)
        self.assertEqual(design["params"]["size_mm"], 130.0)
        self.assertEqual(design["filename_base"], "meshmint-twisted_vase-7")
        stats = report["stats"]
        self.assertTrue(stats["watertight"])
        self.assertEqual(stats["nonmanifold_edges"], 0)
        self.assertTrue(report["print_ready"])
        self.assertEqual(report["warnings"], [])
        self.assertEqual(mesh["vertex_count"], stats["vertices"])
        self.assertEqual(mesh["triangle_count"], stats["triangles"])
        self.assertEqual(len(mesh["vertices"]), stats["vertices"])
        self.assertEqual(len(mesh["normals"]), stats["vertices"])
        self.assertEqual(len(mesh["triangles"]), stats["triangles"])
        n = len(mesh["vertices"])
        for tri in mesh["triangles"][:50]:
            self.assertTrue(all(isinstance(i, int) and 0 <= i < n for i in tri))
        size = stats["bbox_mm"]["size"]
        self.assertEqual(size[2], 130.0)
        self.assertAlmostEqual(size[0], size[1], places=3)
        self.assertGreater(size[0], 60.0)
        self.assertEqual(stats["triangles"], 10880)

    def test_generate_is_deterministic_and_seed_sensitive(self) -> None:
        a = self.post_json("/api/generate", TEXT_PAYLOAD)
        b = self.post_json("/api/generate", TEXT_PAYLOAD)
        self.assertEqual(a[2], b[2])
        changed = self.post_json("/api/generate", {**TEXT_PAYLOAD, "seed": 8})
        self.assertEqual(changed[0], 200)
        self.assertEqual(changed[2]["design"]["seed"], 8)
        self.assertNotEqual(a[2]["mesh"]["vertices"], changed[2]["mesh"]["vertices"])

    def test_auto_family_and_variant(self) -> None:
        status, _, data = self.post_json(
            "/api/generate", {"prompt": "一枚齿轮勋章，16 齿，外径约 110 mm", "seed": 16, "family": "auto"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(data["design"]["family"], "gear_medal")
        self.assertEqual(data["design"]["variant"], "gear")
        self.assertEqual(data["design"]["params"]["ribs"], 16)
        self.assertEqual(data["report"]["stats"]["bbox_mm"]["size"][0], 109.7717)
        self.assertEqual(data["report"]["stats"]["triangles"], 6656)

    def test_params_override_prompt(self) -> None:
        payload = {
            "prompt": "扭转花瓶，高约 200 mm，8 道棱", "seed": 1, "family": "twisted_vase",
            "params": {"size_mm": 90, "ribs": 6, "detail": 32},
        }
        status, _, data = self.post_json("/api/generate", payload)
        self.assertEqual(status, 200)
        self.assertEqual(data["design"]["params"]["size_mm"], 90.0)
        self.assertEqual(data["design"]["params"]["ribs"], 6)
        self.assertEqual(data["design"]["params"]["detail"], 32)
        self.assertEqual(data["report"]["stats"]["bbox_mm"]["size"][2], 90.0)

    def test_generate_validation_errors(self) -> None:
        cases = [
            ({}, "invalid_input"),
            ({"prompt": ""}, "invalid_input"),
            ({"prompt": "花瓶", "seed": -1}, "invalid_input"),
            ({"prompt": "花瓶", "seed": True}, "invalid_input"),
            ({"prompt": "花瓶", "seed": "7"}, "invalid_input"),
            ({"prompt": "花瓶", "family": "teapot"}, "invalid_input"),
            ({"prompt": "花瓶", "params": {"unknown": 1}}, "invalid_input"),
            ({"prompt": "花瓶", "params": {"size_mm": 9999}}, "invalid_input"),
            ({"prompt": "x" * 501}, "invalid_input"),
            ({"prompt": 7}, "invalid_input"),
            ({"prompt": "花瓶", "params": [1, 2]}, "invalid_input"),
            ({"prompt": "花瓶", "family": 5}, "invalid_input"),
        ]
        for payload, code in cases:
            with self.subTest(payload=payload):
                status, headers, data = self.post("/api/generate", payload)
                self.assert_error(status, headers, data, 400, code)

    def test_generate_transport_errors(self) -> None:
        status, headers, data = self.post("/api/generate", {"prompt": "花瓶"}, content_type="text/plain")
        self.assertEqual(status, 415)
        self.assertEqual(json.loads(data)["error"]["code"], "unsupported_media_type")
        status, headers, data = self.post("/api/generate", b"{not json")
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(data)["error"]["code"], "bad_request")
        status, headers, data = self.post("/api/generate", b"[1,2,3]")
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(data)["error"]["code"], "bad_request")
        # GET on a POST-only API path is a JSON 404, not a crash.
        status, headers, data = self.get("/api/generate")
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(data)["error"]["code"], "not_found")


class ExportApiTests(LocalServer):
    def test_export_all_formats_matches_library(self) -> None:
        mesh, design, _ = generate_text(**TEXT_PAYLOAD)
        for fmt in ("stl", "obj", "glb"):
            with self.subTest(fmt=fmt):
                status, headers, data = self.post("/api/export", {**TEXT_PAYLOAD, "format": fmt, "kind": "text"})
                self.assertEqual(status, 200)
                self.assertEqual(headers["Content-Type"], MIME_TYPES[fmt])
                self.assertEqual(headers["Cache-Control"], "no-store")
                self.assertEqual(data, export_mesh(mesh, fmt)[0])
                self.assertIn(f'filename="meshmint-twisted_vase-7.{fmt}"', headers["Content-Disposition"])
                self.assertEqual(headers["X-MeshMint-Filename"], f"meshmint-twisted_vase-7.{fmt}")
                self.assertEqual(headers["X-MeshMint-Triangles"], str(len(mesh.faces)))
        status, headers, data = self.post("/api/export", {**TEXT_PAYLOAD, "format": "glb"})
        self.assertEqual(headers["Content-Type"], "model/gltf-binary")
        self.assertEqual(data[:4], b"glTF")

    def test_export_errors(self) -> None:
        status, headers, data = self.post("/api/export", {**TEXT_PAYLOAD, "format": "step"})
        self.assert_error(status, headers, data, 400, "invalid_input")
        status, headers, data = self.post("/api/export", {**TEXT_PAYLOAD, "format": "stl", "kind": "sculpt"})
        self.assert_error(status, headers, data, 400, "invalid_input")
        status, headers, data = self.post("/api/export", {"format": "stl", "kind": "text"})
        self.assert_error(status, headers, data, 400, "invalid_input")

    @unittest.skipUnless(HAS_PILLOW, "Pillow is required for the relief export test")
    def test_export_relief(self) -> None:
        image_b64 = base64.b64encode(DEMO.read_bytes()).decode("ascii")
        payload = {
            "kind": "relief", "format": "stl",
            "image_base64": image_b64,
            "params": {"width_mm": 80, "depth_mm": 5, "base_mm": 2, "max_grid": 24, "mode": "luminance"},
        }
        status, headers, data = self.post("/api/export", payload)
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "model/stl")
        self.assertEqual(len(data), 84 + 50 * int.from_bytes(data[80:84], "little"))
        self.assertEqual(headers["X-MeshMint-Filename"], "meshmint-relief-24-luminance.stl")


class ReliefApiTests(LocalServer):
    def relief_payload(self, **overrides):
        payload = {
            "image_base64": base64.b64encode(DEMO.read_bytes()).decode("ascii"),
            "params": {"width_mm": 80, "depth_mm": 5, "base_mm": 2.5, "max_grid": 24, "mode": "blend"},
        }
        payload.update(overrides)
        return payload

    @unittest.skipUnless(HAS_PILLOW, "Pillow required")
    def test_relief_success_plain_base64(self) -> None:
        status, _, data = self.post_json("/api/relief", self.relief_payload())
        self.assertEqual(status, 200, data)
        self.assertTrue(data["ok"])
        design, report, mesh = data["design"], data["report"], data["mesh"]
        self.assertEqual(design["kind"], "relief")
        self.assertEqual(design["mode"], "blend")
        self.assertEqual((design["cols"], design["rows"]), (24, 17))
        self.assertEqual(design["source"], {"width": 420, "height": 300, "format": "PNG"})
        self.assertEqual(design["filename_base"], "meshmint-relief-24-blend")
        stats = report["stats"]
        self.assertTrue(stats["watertight"])
        self.assertEqual(stats["nonmanifold_edges"], 0)
        self.assertTrue(report["print_ready"])
        self.assertEqual(mesh["triangle_count"], stats["triangles"])
        self.assertEqual(mesh["triangle_count"], 2 * 24 * 17 + 3 * 2 * (24 + 17))
        size = stats["bbox_mm"]["size"]
        self.assertAlmostEqual(size[0], 80.0, places=3)
        self.assertAlmostEqual(size[1], 80.0 * 17 / 24, places=2)

    @unittest.skipUnless(HAS_PILLOW, "Pillow required")
    def test_relief_accepts_data_url_and_is_deterministic(self) -> None:
        raw = DEMO.read_bytes()
        data_url = "data:image/png;base64," + base64.b64encode(raw).decode("ascii")
        payload = self.relief_payload(image_base64=data_url)
        payload["params"] = {**payload["params"], "mode": "edges", "max_grid": 16}
        a = self.post_json("/api/relief", payload)
        b = self.post_json("/api/relief", payload)
        self.assertEqual(a[0], 200)
        self.assertEqual(a[2], b[2])
        self.assertEqual(a[2]["design"]["mode"], "edges")
        self.assertTrue(a[2]["report"]["stats"]["watertight"])

    @unittest.skipUnless(HAS_PILLOW, "Pillow required")
    def test_relief_validation_errors(self) -> None:
        bad_cases = [
            ({"params": {"mode": "hologram"}}, 400, "invalid_input"),
            ({"params": {"max_grid": 2}}, 400, "invalid_input"),
            ({"params": {"nope": 1}}, 400, "invalid_input"),
            ({"image_base64": ""}, 400, "invalid_input"),
            ({"image_base64": "not base64 !!!"}, 400, "invalid_input"),
            ({"image_base64": base64.b64encode(b"not an image").decode("ascii")}, 400, "invalid_image"),
            ({"image_base64": "data:image/png;base64"}, 400, "invalid_input"),
        ]
        for patch, expected_status, code in bad_cases:
            with self.subTest(patch=patch):
                payload = self.relief_payload()
                payload.update(patch)
                status, headers, data = self.post("/api/relief", payload)
                self.assert_error(status, headers, data, expected_status, code)
        # Omitting params entirely is allowed: ReliefParams defaults apply.
        status, headers, data = self.post_json(
            "/api/relief", {"image_base64": base64.b64encode(DEMO.read_bytes()).decode()}
        )
        self.assertEqual(status, 200)
        self.assertEqual(data["design"]["mode"], "blend")
        self.assertEqual(data["design"]["max_grid"], 96)
        self.assertTrue(data["ok"])

    def test_missing_pillow_returns_503_with_helpful_message(self) -> None:
        from unittest import mock

        import meshmint.server as server_module

        with mock.patch.object(server_module, "HAS_PILLOW", False), mock.patch(
            "meshmint.imaging.HAS_PILLOW", False
        ):
            status, headers, data = self.post("/api/relief", self.relief_payload())
        self.assertEqual(status, 503)
        error = json.loads(data)["error"]
        self.assertEqual(error["code"], "dependency_missing")
        self.assertIn("Pillow", error["message"])
        self.assertIn("requirements.txt", error["message"])


class WebAssetTests(unittest.TestCase):
    def test_web_files_exist_and_are_self_contained(self) -> None:
        for name in ("index.html", "styles.css", "app.js", "favicon.svg", "demo-relief.png"):
            self.assertTrue((WEB / name).is_file(), name)
        html = (WEB / "index.html").read_text(encoding="utf-8")
        css = (WEB / "styles.css").read_text(encoding="utf-8")
        js = (WEB / "app.js").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r'(?:src|href)\s*=\s*["\'](?:https?:)?//', html))
        self.assertIsNone(re.search(r"@import\s", css))
        self.assertNotIn("url(http", css)
        self.assertNotIn("cdn.", css.lower() + js.lower())
        for attr in ("data-format=\"stl\"", "data-format=\"obj\"", "data-format=\"glb\""):
            self.assertIn(attr, html)
        for needle in ('id="gl"', 'id="gizmo"', 'id="dropzone"', 'role="tablist"', 'aria-label="网格体检与导出"'):
            self.assertIn(needle, html)
        # The page references every local asset it needs and they are all served.
        assets = set(re.findall(r'(?:src|href)="(/static/[^"#]+)"', html))
        self.assertTrue({"/static/styles.css", "/static/app.js", "/static/favicon.svg"} <= assets)
        for asset in assets:
            self.assertTrue((WEB / asset.rsplit("/", 1)[-1]).is_file(), asset)

    def test_script_has_no_inline_event_handlers_or_document_write(self) -> None:
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"\son[a-z]+\s*=\s*[\"']", html, flags=re.I))
        js = (WEB / "app.js").read_text(encoding="utf-8")
        for forbidden in ("document.write", "eval(", "localStorage", "XMLHttpRequest"):
            self.assertNotIn(forbidden, js)
        self.assertGreaterEqual(js.count("fetch("), 4)


class CliTests(unittest.TestCase):
    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli_main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_generate_writes_a_real_stl(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "vase.stl"
            code, out, err = self.run_cli(
                ["generate", "扭转花瓶，高约 130 mm", "--seed", "7", "--family", "twisted_vase", "-o", str(target)]
            )
            self.assertEqual(code, 0, err)
            self.assertIn("MeshMint 已生成真实网格", out)
            self.assertIn("水密封闭", out)
            data = target.read_bytes()
            self.assertEqual(len(data), 84 + 50 * int.from_bytes(data[80:84], "little"))
            self.assertNotEqual(data[:5].lower(), b"solid")
            self.assertIn("vase.stl", out)

    def test_generate_format_follows_flag_and_suffix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            glb = Path(tmp) / "medal.glb"
            code, out, err = self.run_cli(["generate", "齿轮勋章，16 齿", "--seed", "16", "--out", str(glb)])
            self.assertEqual(code, 0, err)
            self.assertEqual(glb.read_bytes()[:4], b"glTF")
            self.assertIn("GLB", out)
            obj = Path(tmp) / "bowl.obj"
            code, out, err = self.run_cli(["generate", "花瓣碗，宽约 150 mm", "--seed", "21", "-o", str(obj)])
            self.assertEqual(code, 0, err)
            self.assertTrue(obj.read_text(encoding="utf-8").startswith("# MeshMint OBJ"))

    @unittest.skipUnless(HAS_PILLOW, "Pillow required")
    def test_relief_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "relief.stl"
            code, out, err = self.run_cli(
                ["relief", str(DEMO), "--width", "80", "--depth", "5", "--base", "2", "--grid", "24",
                 "--mode", "edges", "-o", str(target)]
            )
            self.assertEqual(code, 0, err)
            self.assertIn("图片浮雕", out)
            self.assertIn("水密封闭", out)
            self.assertTrue(target.is_file())
            data = target.read_bytes()
            self.assertEqual(len(data), 84 + 50 * int.from_bytes(data[80:84], "little"))

    def test_families_listing_and_version(self) -> None:
        code, out, err = self.run_cli(["families"])
        self.assertEqual(code, 0, err)
        for name in ("扭转花瓶", "折纸灯笼", "扭纹环饰", "花瓣碗", "齿轮勋章", "罗马立柱"):
            self.assertIn(name, out)
        self.assertIn("图片浮雕", out)
        with self.assertRaises(SystemExit) as ctx:
            self.run_cli(["--version"])
        self.assertEqual(ctx.exception.code, 0)

    def test_cli_errors_are_friendly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = self.run_cli(["generate", "", "--out", str(Path(tmp) / "x.stl")])
            self.assertEqual(code, 2)
            self.assertIn("MeshMint 错误", err)
            code, out, err = self.run_cli(["generate", "花瓶", "--size", "9999", "-o", str(Path(tmp) / "x.stl")])
            self.assertEqual(code, 2)
            self.assertIn("MeshMint 错误", err)
            code, out, err = self.run_cli(["relief", str(Path(tmp) / "missing.png")])
            self.assertEqual(code, 2)
            self.assertIn("找不到图片文件", err)
            bad = Path(tmp) / "broken.png"
            bad.write_bytes(b"not an image")
            code, out, err = self.run_cli(["relief", str(bad)])
            self.assertEqual(code, 2)
            self.assertIn("图片", err)


if __name__ == "__main__":
    unittest.main()
