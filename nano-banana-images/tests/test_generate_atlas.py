from __future__ import annotations

import importlib.util
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "generate_atlas.py"
SPEC = importlib.util.spec_from_file_location("generate_atlas", SCRIPT)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class Response:
    def __init__(self, value, *, raw=False):
        self.value = value
        self.raw = raw

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.value if self.raw else json.dumps(self.value).encode()


class GenerateAtlasTests(unittest.TestCase):
    def test_submit_once_poll_and_download(self):
        responses = [
            Response({"code": "200", "data": {"id": "pred-1", "status": "created"}}),
            Response({"code": "200", "data": {
                "id": "pred-1", "status": "completed",
                "outputs": ["https://cdn.example.invalid/image.png"],
            }}),
            Response(b"\x89PNG\r\n\x1a\nimage", raw=True),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            prompt = Path(tmp) / "prompt.json"
            output = Path(tmp) / "image.png"
            prompt.write_text(json.dumps({"prompt": "test", "api_parameters": {"aspect_ratio": "1:1"}}))
            with (
                mock.patch.dict(MODULE.os.environ, {"ATLASCLOUD_API_KEY": "test-key"}),
                mock.patch.object(MODULE.urllib.request, "urlopen", side_effect=responses) as urlopen,
                mock.patch.object(MODULE.time, "sleep"),
                mock.patch.object(MODULE.sys, "argv", ["generate_atlas.py", str(prompt), str(output)]),
            ):
                result = MODULE.main()
            self.assertEqual(output.read_bytes(), b"\x89PNG\r\n\x1a\nimage")
        self.assertEqual(result, 0)
        methods = [call.args[0].method for call in urlopen.call_args_list[:2]]
        self.assertEqual(methods, ["POST", "GET"])
        payload = json.loads(urlopen.call_args_list[0].args[0].data.decode())
        self.assertEqual(payload["model"], "google/nano-banana-2-lite/text-to-image")
        self.assertEqual(payload["aspect_ratio"], "1:1")
        self.assertEqual(payload["resolution"], "1k")

    def test_post_failure_is_not_retried(self):
        with tempfile.TemporaryDirectory() as tmp:
            prompt = Path(tmp) / "prompt.json"
            prompt.write_text(json.dumps({"prompt": "test"}))
            with (
                mock.patch.dict(MODULE.os.environ, {"ATLASCLOUD_API_KEY": "test-key"}),
                mock.patch.object(
                    MODULE.urllib.request,
                    "urlopen",
                    side_effect=urllib.error.URLError("network down"),
                ) as urlopen,
                mock.patch.object(MODULE.sys, "argv", ["generate_atlas.py", str(prompt), str(Path(tmp) / "out.png")]),
            ):
                result = MODULE.main()
        self.assertEqual(result, 1)
        self.assertEqual(urlopen.call_count, 1)
        self.assertEqual(urlopen.call_args.args[0].method, "POST")

    def test_prediction_get_retries_only_transient_errors(self):
        transient = urllib.error.HTTPError(
            "https://api.atlascloud.ai/api/v1/model/prediction/pred-1",
            503,
            "unavailable",
            {},
            io.BytesIO(b""),
        )
        with (
            mock.patch.object(
                MODULE,
                "_request_json",
                side_effect=[
                    transient,
                    {"code": 200, "data": {"status": "completed", "outputs": ["https://cdn/x.png"]}},
                ],
            ) as request_json,
            mock.patch.object(MODULE.time, "sleep"),
        ):
            result = MODULE.poll_prediction(
                "test-key", "pred-1", timeout=5, max_attempts=2,
                initial_delay=0.01, max_delay=0.02,
            )
        self.assertEqual(result["status"], "completed")
        self.assertEqual(request_json.call_count, 2)


if __name__ == "__main__":
    unittest.main()
