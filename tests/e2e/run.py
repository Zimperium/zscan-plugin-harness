#!/usr/bin/env python3

import json
import platform
import subprocess
import tempfile
import threading
import unittest
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


ROOT = Path(__file__).resolve().parents[2]
BUILD_ID = "e2e-build"
ASSESSMENT_ID = "e2e-assessment"
FINDINGS = {
    "findings": [
        {"severity": "high", "accepted_status": False},
        {"severity": "low", "accepted_status": True},
    ]
}
UPLOAD_RESPONSE = {
    "zdevAppId": "e2e-app",
    "buildId": BUILD_ID,
    "buildUploadedAt": "2026-12-01T00:00:00Z",
    "zdevUploadResponse": {
        "appBuildVersion": "1",
        "bundleIdentifier": "com.example.e2e",
        "appVersion": "1.0",
    },
    "uploadMetadata": {"uploadedBy": "e2e-test"},
    "teamId": "existing-team",
}


class MockZScanHandler(BaseHTTPRequestHandler):
    def _respond(self, status, body, content_type="application/json"):
        if isinstance(body, dict):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        path = urlsplit(self.path).path

        if path == "/api/auth/v1/api_keys/login":
            credentials = json.loads(body)
            if credentials != {"clientId": "e2e-client", "secret": "e2e-secret"}:
                self._respond(401, {"error": "unexpected test credentials"})
                return
            self._respond(200, {
                "accessToken": "e2e-access-token",
                "refreshToken": "e2e-refresh-token",
            })
            return

        if path == "/api/zdev-upload/public/v1/uploads/build":
            if (
                self.headers.get("Authorization") != "Bearer e2e-access-token"
                or "multipart/form-data" not in self.headers.get("Content-Type", "")
                or b'filename="app.apk"' not in body
                or b"e2e-apk-content" not in body
            ):
                self._respond(400, {"error": "upload request did not contain the test build"})
                return
            self._respond(200, UPLOAD_RESPONSE)
            return

        if path == "/api/auth/v1/api_keys/access":
            if json.loads(body) != {"refreshToken": "e2e-refresh-token"}:
                self._respond(401, {"error": "unexpected refresh token"})
                return
            self._respond(200, {
                "accessToken": "e2e-refreshed-token",
                "refreshToken": "e2e-refreshed-refresh-token",
            })
            return

        self._respond(404, {"error": f"unexpected POST path: {path}"})

    def do_GET(self):
        parsed_url = urlsplit(self.path)
        if self.headers.get("Authorization") not in {
            "Bearer e2e-access-token",
            "Bearer e2e-refreshed-token",
        }:
            self._respond(401, {"error": "missing or unexpected access token"})
            return

        if parsed_url.path == "/api/zdev-app/public/v1/assessments/status":
            if parse_qs(parsed_url.query).get("buildId") != [BUILD_ID]:
                self._respond(400, {"error": "unexpected build ID"})
                return
            self._respond(200, {
                "zdevMetadata": {"analysis": "Done"},
                "id": ASSESSMENT_ID,
            })
            return

        report_prefix = f"/api/zdev-app/public/v1/assessments/{ASSESSMENT_ID}/"
        if parsed_url.path == report_prefix + "json":
            self._respond(200, FINDINGS)
            return
        if parsed_url.path == report_prefix + "sarif":
            self._respond(200, {
                "version": "2.1.0",
                "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
                "runs": [],
            })
            return

        self._respond(404, {"error": f"unexpected GET path: {parsed_url.path}"})

    def log_message(self, _format, *_args):
        pass


class PluginContainerE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image = f"zscan-plugin-harness:e2e-{uuid.uuid4().hex[:12]}"
        subprocess.run(
            ["docker", "build", "--tag", cls.image, str(ROOT)],
            check=True,
        )
        cls.server = ThreadingHTTPServer(("0.0.0.0", 0), MockZScanHandler)
        cls.server_thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.server_thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.server_thread.join()
        subprocess.run(
            ["docker", "image", "rm", "--force", cls.image],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def run_plugin(self, workspace, extra_env=None):
        env = {
            "PLUGIN_SERVER_URL": f"http://host.docker.internal:{self.server.server_port}",
            "PLUGIN_CLIENT_ID": "e2e-client",
            "PLUGIN_CLIENT_SECRET": "e2e-secret",
            "PLUGIN_INPUT_FILE": "app.apk",
            "PLUGIN_REPORT_FORMAT": "sarif,json",
            "PLUGIN_RETRY_ATTEMPTS": "1",
            "PLUGIN_RETRY_DELAY_SECONDS": "0",
            "PLUGIN_STATUS_POLL_INTERVAL_SECONDS": "5",
            "PLUGIN_STATUS_TIMEOUT_MINUTES": "1",
            "PLUGIN_REPORT_TIMEOUT_MINUTES": "1",
            "PLUGIN_REPORT_POLL_INTERVAL_SECONDS": "1",
            "DRONE_OUTPUT": "/harness/harness-output.env",
        }
        env.update(extra_env or {})

        command = ["docker", "run", "--rm"]
        if platform.system() == "Linux":
            command.extend(["--add-host", "host.docker.internal:host-gateway"])
        command.extend(["--volume", f"{workspace}:/harness"])
        for key, value in env.items():
            command.extend(["--env", f"{key}={value}"])
        command.append(self.image)
        return subprocess.run(command, capture_output=True, text=True, timeout=120)

    def make_workspace(self):
        workspace = tempfile.TemporaryDirectory()
        Path(workspace.name, "app.apk").write_bytes(b"e2e-apk-content")
        return workspace

    def test_reports_are_written_to_harness_workspace_and_exported(self):
        with self.make_workspace() as workspace:
            result = self.run_plugin(workspace)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            report_stem = f"zscan-results-{ASSESSMENT_ID}"
            json_report = Path(workspace, f"{report_stem}.json")
            sarif_report = Path(workspace, f"{report_stem}.sarif")
            output_file = Path(workspace, "harness-output.env")

            self.assertTrue(json_report.is_file())
            self.assertEqual(json.loads(json_report.read_text()), FINDINGS)
            self.assertTrue(sarif_report.is_file())
            self.assertEqual(json.loads(sarif_report.read_text())["version"], "2.1.0")
            self.assertIn(
                f"ZSCAN_OUTPUT_FILE=./{report_stem}.json",
                output_file.read_text(),
            )
            self.assertIn("Findings summary:", result.stdout)

    def test_findings_gate_fails_the_plugin_step(self):
        with self.make_workspace() as workspace:
            result = self.run_plugin(
                workspace,
                {
                    "PLUGIN_FAIL_ON_SCAN_FINDINGS": "true",
                    "PLUGIN_SCAN_EVALUATION_MODE": "unaccepted_finding_only",
                    "PLUGIN_MINIMUM_SEVERITY": "high",
                },
            )
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn(
                "scan findings met the configured criteria",
                result.stdout,
            )
            self.assertTrue(Path(workspace, f"zscan-results-{ASSESSMENT_ID}.json").is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
