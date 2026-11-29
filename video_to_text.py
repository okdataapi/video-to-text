#!/usr/bin/env python3
"""video-to-text：把抖音、小红书、快手、B站等平台的视频链接转成文字，输出 txt、SRT、VTT、Markdown 或 JSON。

贴分享链接（或整段分享文案）就行，平台从链接自动识别。文字来自 okdata 社媒数据 API（https://okdata.online），
按次计费，价格见 PLATFORMS。Python 3.9+，只用标准库。Key 放在环境变量 OKDATA_API_KEY。

    video-to-text https://v.douyin.com/xxxxxx/
    video-to-text "3.87 复制打开抖音，看看【某某的作品】… https://v.douyin.com/xxxxxx/ " --format srt -o a.srt
    video-to-text -f links.txt --format md -o transcripts/
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import sys
import time
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

VERSION = "0.1.0"
SOURCE = "gh-video-to-text"
SIGN_UP = f"https://okdata.online/zh/signup/?src={SOURCE}"
API = os.environ.get("OKDATA_BASE_URL", "https://api.okdata.online").rstrip("/")
FORMATS = ("txt", "srt", "vtt", "md", "json")
RETRY_STATUSES = {429, 500, 502, 503, 504}
URL_IN_TEXT = re.compile(r"https?://[^\s　-〿＀-￯<>\"'，。！？【】]+")


class Platform(NamedTuple):
    name: str          # okdata platform id
    label: str         # 中文名
    capability: str    # okdata capability id
    price: Decimal     # per call, as the API's describe states it
    hosts: tuple       # link hosts (a host matches itself and its subdomains)
    by_url: bool       # True: the API reads the id from the link; False: we pass an id
    takes_lang: bool


PLATFORMS: Dict[str, Platform] = {p.name: p for p in [
    Platform("douyin", "抖音", "douyin.videos.transcript.get", Decimal("0.044"), ("douyin.com", "iesdouyin.com"), True, False),
    Platform("xiaohongshu", "小红书", "xiaohongshu.videos.transcript.get", Decimal("0.084"), ("xiaohongshu.com", "xhslink.com"), True, False),
    Platform("kuaishou", "快手", "kuaishou.videos.transcript.get", Decimal("0.044"), ("kuaishou.com", "gifshow.com", "chenzhongtech.com"), True, False),
    Platform("bilibili", "B站", "bilibili.videos.transcript.get", Decimal("0.003"), ("bilibili.com",), False, True),
    Platform("weibo", "微博", "weibo.videos.transcript.get", Decimal("0.044"), ("weibo.com", "weibo.cn"), True, False),
    Platform("toutiao", "今日头条", "toutiao.videos.transcript.get", Decimal("0.044"), ("toutiao.com",), True, False),
    Platform("xigua", "西瓜视频", "xigua.videos.transcript.get", Decimal("0.044"), ("ixigua.com",), True, False),
    Platform("tiktok", "TikTok", "tiktok.videos.transcript.get", Decimal("0.002"), ("tiktok.com",), True, True),
    Platform("youtube", "YouTube", "youtube.videos.transcript.get", Decimal("0.004"), ("youtube.com", "youtu.be", "youtube-nocookie.com"), False, True),
    Platform("instagram", "Instagram", "instagram.posts.transcript.get", Decimal("0.004"), ("instagram.com",), True, False),
    Platform("x", "X", "x.posts.transcript.get", Decimal("0.042"), ("x.com", "twitter.com"), True, False),
    Platform("reddit", "Reddit", "reddit.posts.transcript.get", Decimal("0.004"), ("reddit.com", "redd.it"), True, False),
]}

BV_ID = re.compile(r"(BV[0-9A-Za-z]{10})")
YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
YT_PATH = re.compile(r"^/(?:shorts|live|embed|v|e)/([A-Za-z0-9_-]{11})")


class Target(NamedTuple):
    platform: Platform
    url: Optional[str]
    id: Optional[str]

    @property
    def key(self) -> str:
        return f"{self.platform.name}:{self.id or self.url}"


class ApiError(Exception):
    def __init__(self, code: str, message: str, *, charged: Optional[bool] = False, retry: str = "no",
                 retry_after: Optional[float] = None) -> None:
        super().__init__(f"{code}: {message}")
        self.code, self.charged, self.retry, self.retry_after = code, charged, retry, retry_after


# --- links ----------------------------------------------------------------------------------------

def _host_matches(host: str, domains: tuple) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def _bilibili_id(url: str) -> str:
    parts = urlsplit(url)
    if (parts.hostname or "").lower() == "b23.tv" or (parts.hostname or "").endswith(".b23.tv"):
        raise ValueError(f"b23.tv 短链请先在浏览器打开，复制地址栏里带 BV 号的链接：{url}")
    found = BV_ID.search(parts.path) or BV_ID.search(parts.query)
    if not found:
        raise ValueError(f"链接里没有 BV 号：{url}")
    return found.group(1)


def _youtube_id(url: str) -> str:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if _host_matches(host, ("youtu.be",)):
        candidate = parts.path.strip("/").split("/")[0]
    else:
        found = YT_PATH.match(parts.path)
        candidate = found.group(1) if found else (parse_qs(parts.query).get("v") or [""])[0]
    if not YT_ID.match(candidate):
        raise ValueError(f"不是 YouTube 视频链接：{url}")
    return candidate


def parse_target(text: str, platform: Optional[str] = None) -> Target:
    """A link, a pasted share text with a link inside, or a bare id (with platform, or a BV id) -> Target."""
    text = text.strip()
    found = URL_IN_TEXT.search(text)
    if not found:
        if BV_ID.fullmatch(text) and platform in (None, "bilibili"):
            return Target(PLATFORMS["bilibili"], None, text)
        if platform and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", text):
            return Target(PLATFORMS[platform], None, text)
        raise ValueError(f"没找到链接：{text!r}（纯 ID 请加 --platform）")
    url = found.group(0).rstrip(".,;)")
    host = (urlsplit(url).hostname or "").lower()
    if _host_matches(host, ("b23.tv",)):
        _bilibili_id(url)  # raises with a hint
    for p in PLATFORMS.values():
        if _host_matches(host, p.hosts):
            if platform and platform != p.name:
                raise ValueError(f"链接是{p.label}的，不是 --platform {platform}：{url}")
            if p.name == "bilibili":
                return Target(p, None, _bilibili_id(url))
            if p.name == "youtube":
                return Target(p, None, _youtube_id(url))
            return Target(p, url, None)
    if "channels.weixin.qq.com" in host or host.endswith("weixin.qq.com"):
        raise ValueError(f"视频号暂时没有转文字接口：{url}")
    raise ValueError(f"认不出是哪个平台的链接：{url}")


def read_inputs(items: List[str], files: List[str]) -> List[str]:
    """Links from the command line, then from each file (one per line, # comments skipped; - is stdin)."""
    lines = list(items)
    for name in files:
        text = sys.stdin.read() if name == "-" else Path(name).read_text(encoding="utf-8")
        lines += [ln for ln in (raw.strip() for raw in text.splitlines()) if ln and not ln.startswith("#")]
    return lines


# --- okdata API -----------------------------------------------------------------------------------

def fetch(target: Target, lang: Optional[str], key: str, sleep: Callable[[float], None] = time.sleep) -> Dict[str, Any]:
    """One paid call; retries reuse the Idempotency-Key, so a lost answer is not charged twice (a retry after a
    data-source failure may be)."""
    p = target.platform
    params = {"url": target.url, "id": target.id, "lang": lang if p.takes_lang else None, "view": "standard"}
    query = urlencode({k: v for k, v in params.items() if v})
    path = "/".join(p.capability.split("."))
    headers = {"Authorization": f"Bearer {key}", "Idempotency-Key": str(uuid.uuid4()), "Accept": "application/json",
               "User-Agent": f"{SOURCE}/{VERSION}"}
    return request_json(f"{API}/v1/{path}?{query}", headers, sleep)


def _http_error(exc: HTTPError) -> ApiError:
    try:
        body = json.loads(exc.read().decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        body = None
    if isinstance(body, dict) and "code" in body:
        return ApiError(str(body["code"]), str(body.get("message")), charged=body.get("charged", False),
                        retry=str(body.get("retry", "no")), retry_after=body.get("retry_after_seconds"))
    return ApiError(f"http_{exc.code}", str(exc.reason), charged=None, retry="yes" if exc.code in RETRY_STATUSES else "no")


def request_json(url: str, headers: Dict[str, str], sleep: Callable[[float], None] = time.sleep) -> Dict[str, Any]:
    """GET with up to 2 retries on the same Idempotency-Key: a lost answer is replayed, not charged again, but a
    retry after a data-source failure may be charged again. After a lost answer the call may still be running on
    the server: wait for it, and if we give up, say the charge is unknown."""
    retries, waits, ambiguous = 0, 0, False
    while True:
        try:
            with urlopen(Request(url, headers=headers), timeout=180) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            if isinstance(body, dict) and body.get("code") == "ok":
                return body
            err = (ApiError(str(body.get("code")), str(body.get("message"))) if isinstance(body, dict)
                   else ApiError("bad_response", "unexpected answer", charged=None, retry="same_key"))
        except HTTPError as exc:
            err = _http_error(exc)
        except (OSError, ValueError, http.client.HTTPException) as exc:  # network, timeout, cut-off or non-JSON body
            err = ApiError("connection_error", str(exc), charged=None, retry="same_key")
        ambiguous = ambiguous or err.charged is None
        if ambiguous and err.code == "rate_limited" and waits < 5:
            waits += 1
            sleep(_wait(err.retry_after, 1.0))
            continue
        if err.retry not in ("yes", "same_key") or retries == 2:
            if ambiguous and err.charged is False:
                err.charged = None  # an earlier attempt may still finish and be billed
            raise err
        sleep(_wait(err.retry_after, 2.0 ** retries))
        retries += 1


def _wait(value: Any, default: float) -> float:
    """Seconds to sleep: the server's hint if it is a sane number, capped at 30."""
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return default
    return min(max(seconds, 0.0), 30.0)


def use_utf8() -> None:
    """Chinese text in and out, also on Windows consoles and pipes."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace" if stream is sys.stderr else "strict")


# --- formats --------------------------------------------------------------------------------------

def clock(seconds: float, sep: str = ",") -> str:
    """3725.5 -> 01:02:05,500 (SRT) or 01:02:05.500 (VTT)."""
    ms = int(round(max(0.0, float(seconds)) * 1000))
    h, rest = divmod(ms, 3_600_000)
    m, rest = divmod(rest, 60_000)
    s, ms = divmod(rest, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def short_clock(seconds: float) -> str:
    h, rest = divmod(int(seconds), 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _timed(t: Dict[str, Any]) -> List[Dict[str, Any]]:
    segments = t.get("segments") or []
    if not segments:
        raise ValueError("没有带时间的分段")
    return segments


def render(t: Dict[str, Any], fmt: str, source: str = "") -> str:
    if fmt == "json":
        return json.dumps(t, ensure_ascii=False, indent=2) + "\n"
    if fmt == "txt":
        return (t.get("text") or "".join(s["text"] for s in t.get("segments") or [])).strip() + "\n"
    if fmt == "srt":
        return "\n".join(f"{i}\n{clock(s['start'])} --> {clock(s['end'])}\n{s['text'].strip()}\n"
                         for i, s in enumerate(_timed(t), 1))
    if fmt == "vtt":
        return "WEBVTT\n\n" + "\n".join(f"{clock(s['start'], '.')} --> {clock(s['end'], '.')}\n{s['text'].strip()}\n"
                                        for s in _timed(t))
    if fmt == "md":
        lines = [f"# 视频文字稿 {source or t.get('video_id', '')}".rstrip(), ""]
        lines += [f"- `{short_clock(s['start'])}` {s['text'].strip()}" for s in _timed(t)]
        return "\n".join(lines) + "\n"
    raise ValueError(f"unknown format {fmt}")


# --- command line ---------------------------------------------------------------------------------

def _file_name(target: Target, item: Dict[str, Any], index: int) -> str:
    raw = str(item.get("video_id") or target.id or index)
    return f"{target.platform.name}-{re.sub(r'[^A-Za-z0-9_-]', '_', raw)}"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="video-to-text",
                                description="抖音、小红书、快手、B站等视频链接转文字（okdata 社媒数据 API，按次计费）。")
    p.add_argument("links", nargs="*", help="视频链接、整段分享文案，或纯 ID（配合 --platform）")
    p.add_argument("-f", "--file", action="append", default=[], help="链接文件，一行一个（# 开头的行跳过）；- 表示标准输入")
    p.add_argument("--platform", choices=sorted(PLATFORMS), help="纯 ID 时指定平台；链接会自动识别")
    p.add_argument("--lang", help="字幕语言，只对 B站、TikTok、YouTube 有效，例如 zh、en")
    p.add_argument("--format", choices=FORMATS, default="txt")
    p.add_argument("-o", "--output", help="一个视频写到文件，多个视频写到文件夹；默认打印到屏幕")
    p.add_argument("--budget", type=Decimal, default=Decimal("1"), help="可能花费超过这个数（美元，默认 1）就不跑")
    p.add_argument("--dry-run", action="store_true", help="只算钱，不调用")
    p.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    use_utf8()
    p = build_parser()
    args = p.parse_args(argv)
    try:
        raw = read_inputs(args.links, args.file)
        targets = list({t.key: t for t in (parse_target(x, args.platform) for x in raw)}.values())  # unique, in order
    except (ValueError, OSError) as err:
        p.error(str(err))
    if not targets:
        p.error("给一个视频链接，或用 -f 指定链接文件")
    cost = sum((t.platform.price for t in targets), Decimal("0"))
    print(f"{len(targets)} 个视频，最多 ${cost}", file=sys.stderr)
    if args.dry_run:
        for t in targets:
            print(f"  {t.platform.label}  ${t.platform.price}  {t.id or t.url}", file=sys.stderr)
        return 0
    if cost > args.budget:
        print(f"超过 --budget ${args.budget}，没有调用", file=sys.stderr)
        return 3
    key = os.environ.get("OKDATA_API_KEY", "").strip()
    if not key:
        print(f"缺少 OKDATA_API_KEY。先在 {SIGN_UP} 注册拿 key。", file=sys.stderr)
        return 2

    folder = Path(args.output) if args.output and (len(targets) > 1 or Path(args.output).is_dir()) else None
    if folder:
        folder.mkdir(parents=True, exist_ok=True)
    spent, failed = Decimal("0"), 0
    for index, target in enumerate(targets, 1):
        label = target.id or target.url
        try:
            body = fetch(target, args.lang, key)
        except ApiError as err:
            failed += 1
            print(f"{label}: {err}（扣费：{_charged(err.charged)}）", file=sys.stderr)
            if err.code in ("unauthorized", "insufficient_balance", "key_budget_exceeded"):
                return 1
            continue
        spent += Decimal(str((body.get("meta") or {}).get("billing", {}).get("amount", "0")))
        item = (body.get("data") or {}).get("item") or {}
        fmt = args.format
        try:
            text = render(item, fmt, target.url or label)
        except (KeyError, TypeError, ValueError) as exc:
            # Already paid for: keep the raw answer rather than lose it.
            print(f"{label}: 转不成 {fmt}（{exc}），改存原始 JSON", file=sys.stderr)
            fmt, text = "json", render(item, "json")
        if folder:
            (folder / f"{_file_name(target, item, index)}.{fmt}").write_text(text, encoding="utf-8")
        elif args.output:
            Path(args.output).write_text(text, encoding="utf-8")
        else:
            sys.stdout.write(text)
    print(f"完成 {len(targets) - failed}/{len(targets)}，花费 ${spent}", file=sys.stderr)
    return 1 if failed == len(targets) else 0


def _charged(value: Optional[bool]) -> str:
    return "未知" if value is None else ("是" if value else "否")


if __name__ == "__main__":
    sys.exit(main())
