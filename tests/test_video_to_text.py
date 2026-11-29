"""Runs video_to_text.py against a local mock of the okdata API. No network, no real key."""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
os.environ["NO_PROXY"] = "*"

import video_to_text as v2t  # noqa: E402
from mock_okdata import TEST_KEY, MockOkdata, error, ok  # noqa: E402

DOUYIN_PATH = "/v1/douyin/videos/transcript/get"
XHS_PATH = "/v1/xiaohongshu/videos/transcript/get"
BILI_PATH = "/v1/bilibili/videos/transcript/get"
SHARE = "7.43 复制打开抖音，看看【某某的作品】用 AI 写代码 # 编程 https://v.douyin.com/iAbC123/ U@L.Ji 09/12 mDH:/"
TRANSCRIPT = {"video_id": "7616698712974233253", "lang": "zh", "text": "从创建一个项目开始。然后开始功能开发。",
              "segments": [{"start": 0, "end": 2.787, "text": "从创建一个项目开始。"},
                           {"start": 3725.5, "end": 3727.25, "text": "然后开始功能开发。"}]}


class ParseTargetTest(unittest.TestCase):
    def test_share_text_and_links_pick_the_platform(self) -> None:
        cases = {
            SHARE: ("douyin", "https://v.douyin.com/iAbC123/"),
            "https://www.douyin.com/video/7616698712974233253": ("douyin", "https://www.douyin.com/video/7616698712974233253"),
            "看看这篇 http://xhslink.com/a/AbCd，复制本条信息": ("xiaohongshu", "http://xhslink.com/a/AbCd"),
            "https://www.xiaohongshu.com/explore/64c8df3b000000001700cdbc?xsec_token=x": ("xiaohongshu", None),
            "https://v.kuaishou.com/abc123": ("kuaishou", "https://v.kuaishou.com/abc123"),
            "https://weibo.com/2803301701/QhXzW3Hc8": ("weibo", None),
            "https://www.toutiao.com/video/7709296912726114854/": ("toutiao", None),
            "https://www.ixigua.com/7709296912726114854": ("xigua", None),
            "https://www.tiktok.com/@nasa/video/7665840565958872333": ("tiktok", None),
            "https://www.instagram.com/reel/DeCPVhERA8e/": ("instagram", None),
            "https://x.com/OpenAI/status/2120202353907486826": ("x", None),
            "https://www.reddit.com/r/nasa/comments/1nnrvkr/": ("reddit", None),
        }
        for text, (platform, url) in cases.items():
            t = v2t.parse_target(text)
            self.assertEqual(t.platform.name, platform, text)
            self.assertIsNotNone(t.url, text)
            if url:
                self.assertEqual(t.url, url)

    def test_ids_are_extracted_where_the_api_needs_an_id(self) -> None:
        self.assertEqual(v2t.parse_target("https://www.bilibili.com/video/BV1KjoxBoEQJ/?p=1").id, "BV1KjoxBoEQJ")
        self.assertEqual(v2t.parse_target("BV1KjoxBoEQJ").platform.name, "bilibili")
        self.assertEqual(v2t.parse_target("https://youtu.be/dQw4w9WgXcQ?si=a").id, "dQw4w9WgXcQ")
        self.assertEqual(v2t.parse_target("https://m.youtube.com/watch?v=dQw4w9WgXcQ").id, "dQw4w9WgXcQ")
        t = v2t.parse_target("7616698712974233253", "douyin")
        self.assertEqual((t.platform.name, t.id, t.url), ("douyin", "7616698712974233253", None))

    def test_rejects_what_it_cannot_do(self) -> None:
        for bad in ["https://example.com/video/1", "7616698712974233253", "https://b23.tv/abc",
                    "https://channels.weixin.qq.com/web/pages/feed?eid=x", "https://evil.com/douyin.com/video/1",
                    "https://www.bilibili.com/read/cv1", "https://www.youtube.com/channel/UC1"]:
            with self.assertRaises(ValueError, msg=bad):
                v2t.parse_target(bad)
        with self.assertRaises(ValueError):
            v2t.parse_target("https://v.douyin.com/abc/", "kuaishou")


class RenderTest(unittest.TestCase):
    def test_formats(self) -> None:
        self.assertEqual(v2t.render(TRANSCRIPT, "txt"), "从创建一个项目开始。然后开始功能开发。\n")
        srt = v2t.render(TRANSCRIPT, "srt")
        self.assertIn("1\n00:00:00,000 --> 00:00:02,787\n从创建一个项目开始。\n", srt)
        self.assertIn("2\n01:02:05,500 --> 01:02:07,250\n然后开始功能开发。\n", srt)
        self.assertTrue(v2t.render(TRANSCRIPT, "vtt").startswith("WEBVTT\n\n00:00:00.000 --> 00:00:02.787"))
        md = v2t.render(TRANSCRIPT, "md", "https://v.douyin.com/x/")
        self.assertIn("# 视频文字稿 https://v.douyin.com/x/", md)
        self.assertIn("- `1:02:05` 然后开始功能开发。", md)
        self.assertEqual(json.loads(v2t.render(TRANSCRIPT, "json"))["lang"], "zh")

    def test_no_segments_means_no_subtitles(self) -> None:
        flat = {"video_id": "1", "text": "只有全文"}
        self.assertEqual(v2t.render(flat, "txt"), "只有全文\n")
        for fmt in ("srt", "vtt", "md"):
            with self.assertRaises(ValueError):
                v2t.render(flat, fmt)


class CliTest(unittest.TestCase):
    def setUp(self) -> None:
        def douyin(q):
            if q.get("id") == "404":
                return 404, error("not_found")
            return 200, ok("douyin.videos.transcript.get", item=TRANSCRIPT, amount="0.044")

        self.api = MockOkdata({
            DOUYIN_PATH: douyin,
            XHS_PATH: lambda q: (200, ok("x", item={**TRANSCRIPT, "video_id": "64c8df3b000000001700cdbc"}, amount="0.084")),
            BILI_PATH: lambda q: (200, ok("b", item={**TRANSCRIPT, "video_id": q["id"]}, amount="0.003")),
        })
        v2t.API = self.api.url
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self) -> None:
        self.api.close()
        self.tmp.cleanup()

    def run_cli(self, *argv: str, key: str = TEST_KEY) -> tuple:
        os.environ["OKDATA_API_KEY"] = key
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = v2t.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_share_text_prints_text_and_sends_the_link(self) -> None:
        code, out, log = self.run_cli(SHARE)
        self.assertEqual(code, 0, log)
        self.assertEqual(out, "从创建一个项目开始。然后开始功能开发。\n")
        req = self.api.requests[0]
        self.assertEqual(req["path"], DOUYIN_PATH)
        self.assertEqual(req["query"]["url"], "https://v.douyin.com/iAbC123/")
        self.assertNotIn("lang", req["query"])
        self.assertTrue(req["headers"]["idempotency-key"])
        self.assertEqual(req["headers"]["user-agent"], f"gh-video-to-text/{v2t.VERSION}")
        self.assertIn("花费 $0.044", log)

    def test_lang_only_goes_where_it_is_taken(self) -> None:
        self.run_cli("BV1KjoxBoEQJ", "--lang", "en")
        self.assertEqual(self.api.requests[0]["query"]["lang"], "en")
        self.assertEqual(self.api.requests[0]["query"]["id"], "BV1KjoxBoEQJ")

    def test_link_file_mixed_platforms_go_to_a_folder_once_each(self) -> None:
        links = Path(self.tmp.name) / "links.txt"
        links.write_text(f"# 这周要拆的\n{SHARE}\n\nhttps://v.douyin.com/iAbC123/\nhttps://www.xiaohongshu.com/explore/64c8df3b000000001700cdbc\n",
                         encoding="utf-8")
        folder = Path(self.tmp.name) / "out"
        code, _, log = self.run_cli("-f", str(links), "--format", "srt", "-o", str(folder))
        self.assertEqual(code, 0, log)
        self.assertEqual(sorted(p.name for p in folder.iterdir()),
                         ["douyin-7616698712974233253.srt", "xiaohongshu-64c8df3b000000001700cdbc.srt"])
        self.assertEqual(len(self.api.requests), 2)
        self.assertIn("花费 $0.128", log)

    def test_stdin_and_single_file_output(self) -> None:
        target = Path(self.tmp.name) / "a.vtt"
        with mock.patch("sys.stdin", io.StringIO(SHARE + "\n")):
            code, _, log = self.run_cli("-f", "-", "--format", "vtt", "-o", str(target))
        self.assertEqual(code, 0, log)
        self.assertTrue(target.read_text(encoding="utf-8").startswith("WEBVTT"))

    def test_failures_budget_dry_run_and_key(self) -> None:
        code, _, log = self.run_cli("404", "7616698712974233253", "--platform", "douyin")
        self.assertEqual(code, 0)
        self.assertIn("404: not_found", log)
        self.assertEqual(self.run_cli("404", "--platform", "douyin")[0], 1)
        self.assertEqual(self.run_cli(SHARE, "--budget", "0.01")[0], 3)
        code, _, log = self.run_cli(SHARE, "https://www.xiaohongshu.com/explore/64c8df3b000000001700cdbc", "--dry-run", key="")
        self.assertEqual(code, 0)
        self.assertIn("最多 $0.128", log)
        code, _, log = self.run_cli(SHARE, key="")
        self.assertEqual(code, 2)
        self.assertIn("src=gh-video-to-text", log)
        before = len(self.api.requests)
        code, _, log = self.run_cli(SHARE, "BV1KjoxBoEQJ", key="okd_wrong")
        self.assertEqual(code, 1)
        self.assertIn("unauthorized", log)
        self.assertEqual(len(self.api.requests) - before, 1)  # stopped at once

    def test_a_malformed_answer_is_saved_raw_not_lost(self) -> None:
        self.api.routes[DOUYIN_PATH] = lambda q: (200, ok("d", item={"video_id": q.get("id"), "text": "无分段"}, amount="0.044"))
        folder = Path(self.tmp.name) / "raw"
        code, _, log = self.run_cli("111", "222", "--platform", "douyin", "--format", "srt", "-o", str(folder))
        self.assertEqual(code, 0)
        self.assertIn("改存原始 JSON", log)
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["douyin-111.json", "douyin-222.json"])

    def test_retry_reuses_the_idempotency_key(self) -> None:
        calls = []

        def flaky(q):
            calls.append(1)
            return (503, error("upstream_unavailable", retry="yes")) if len(calls) == 1 else (200, ok("d", item=TRANSCRIPT, amount="0.044"))

        self.api.routes[DOUYIN_PATH] = flaky
        with mock.patch.object(v2t.time, "sleep"):
            code, _, log = self.run_cli(SHARE)
        self.assertEqual(code, 0, log)
        keys = {r["headers"]["idempotency-key"] for r in self.api.requests}
        self.assertEqual((len(self.api.requests), len(keys)), (2, 1))

    def test_bad_input_exits_with_usage_error(self) -> None:
        for argv in (["https://vimeo.com/123"], []):
            with self.assertRaises(SystemExit) as ctx, redirect_stderr(io.StringIO()):
                v2t.main(argv)
            self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
