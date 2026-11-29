# video-to-text：抖音、小红书视频转文字

把抖音、小红书、快手等平台的视频链接丢进去，拿到视频里说的话：纯文本、SRT / VTT 字幕、带时间点的 Markdown，或 JSON。
文字来自 [okdata 社媒数据 API](https://okdata.online/zh/?src=gh-video-to-text)，不用平台账号，不用 Cookie，也不用自己下载视频、跑语音识别。

- 直接贴 App 里复制出来的整段分享文案，链接会自己找出来，平台也自动认；
- 一次可以给多个链接，或者一个链接文件；
- 一个 Python 文件，只用标准库，Python 3.9+；
- 按视频计费，抖音每个 $0.044。
- 不想装命令行：直接在 [okdata 控制台的视频转文字](https://okdata.online/zh/console/transcribe/?src=gh-video-to-text) 里贴链接，网页上出文字稿。

## 效果

```bash
$ video-to-text https://www.xiaohongshu.com/explore/64c8df3b000000001700cdbc --format srt
1 个视频，最多 $0.084
1
00:00:00,000 --> 00:00:11,270
新入的便携式咖啡机也太好玩了，还送了一个便携包，差不多两个巴掌大小吧，放在我的办公桌上刚刚好，也不太占空间。

2
00:00:11,270 --> 00:00:19,821
还可以90度180度旋转，只需要加上水、咖啡粉调整一下温度，然后一键萃取就好了。

3
00:00:19,821 --> 00:00:30,349
不到5秒它就出液了，这油脂看起来还挺不错，用萃取的咖啡来做个荔枝冰拿铁吧，看看这效果是不是很不错。
...
完成 1/1，花费 $0.084
```

一条抖音视频转成 Markdown（节选）：

```markdown
# 视频文字稿 7616698712974233253

- `00:00` 你终于开始用cloucode的了，创用不是好用。
- `00:02` 从创建一个项目开始，先帮你创建一个整体的一个开发方案，系统架构，把模块分析啊这些东西功能全部设计好了，项目结构也设计好了。
- `00:12` 然后后面就是开始进行功能开发，自主开发。
- `00:18` 思维方式不一样，自主思考帮你去解决问题，他会反复的测试成功之后，然后他跟你输出牛逼。
```

抖音、小红书这类是从视频声音里语音识别出来的，口语、错别字会原样保留（上面的 “cloucode” 就是），拿去用之前扫一眼。

## 安装

```bash
pipx install git+https://github.com/okdataapi/video-to-text
# 不想装也行：python3 video_to_text.py <链接>
```

在 [okdata](https://okdata.online/zh/signup/?src=gh-video-to-text) 注册拿 key（注册送试用额度），放进环境变量，别写进要提交的脚本里：

```bash
export OKDATA_API_KEY=okd_...
```

## 用法

```bash
# 整段分享文案直接贴，记得加引号
video-to-text "7.43 复制打开抖音，看看【某某的作品】… https://v.douyin.com/xxxxxx/ "

video-to-text https://v.douyin.com/xxxxxx/ --format srt -o 口播.srt     # 字幕文件
video-to-text http://xhslink.com/a/xxxx --format md                    # 带时间点的 Markdown
video-to-text 链接1 链接2 链接3 -o 文字稿/                              # 多个视频，一个视频一个文件
video-to-text -f links.txt --format txt -o 文字稿/                     # 链接文件，一行一个，# 开头的行跳过
pbpaste | video-to-text -f -                                           # 从剪贴板读（macOS）
video-to-text 7616698712974233253 --platform douyin                    # 只有视频 ID 时
video-to-text -f links.txt --dry-run                                   # 先算算要花多少钱，不用 key
```

| 参数 | 说明 |
|---|---|
| `--format` | `txt`（默认）、`srt`、`vtt`、`md`、`json`（全文 + 每段的开始、结束秒数） |
| `-o` | 一个视频写到文件，多个视频写到文件夹，文件名是 `平台-视频ID.格式` |
| `-f` | 链接文件，可以给多次；`-` 表示从标准输入读 |
| `--platform` | 只给纯 ID 时指定平台；给链接不用管 |
| `--lang` | 字幕语言，只对 B站、TikTok、YouTube 有用，比如 `zh`、`en` |
| `--budget` | 这一批可能花的钱超过这个数（美元，默认 1）就不跑 |
| `--dry-run` | 列出每个视频的平台和价格，然后停下 |

同一个视频给了好几次，只取一次。某个视频出错不影响后面的，最后会告诉你成功几个、一共花了多少。

## 拿来做什么

**拆爆款脚本。** 把同行最近点赞最高的十几条视频丢进一个文件，转成 txt，开头三秒怎么说、哪里埋钩子、怎么引导评论，铺开看一目了然。

**喂给 AI 总结。** 文字比视频好处理多了：

```bash
video-to-text https://v.douyin.com/xxxxxx/ | llm "这条视频的核心观点是什么？列 5 条"
video-to-text -f 竞品.txt -o 文字稿/   # 再把整个文件夹交给 Claude、ChatGPT 去对比
```

**做字幕。** `--format srt` 出来的文件可以直接拖进剪映、Premiere 改。

**存档和检索。** 长期关注的账号，定期把视频转成文字存下来，以后用关键词搜“他哪期讲过这个”。

## 支持的平台和价格

| 平台 | 支持的链接 | 文字来源 | 每个视频 |
|---|---|---|---|
| 抖音 | `v.douyin.com` 分享链接、`douyin.com/video/…` | 语音识别 | [$0.044](https://okdata.online/zh/apis/douyin/videos/transcript/get/?src=gh-video-to-text) |
| 小红书 | `xhslink.com` 分享链接、`xiaohongshu.com/explore/…`（视频笔记） | 语音识别 | [$0.084](https://okdata.online/zh/apis/xiaohongshu/videos/transcript/get/?src=gh-video-to-text) |
| 快手 | `v.kuaishou.com`、`kuaishou.com/short-video/…` | 语音识别 | [$0.044](https://okdata.online/zh/apis/kuaishou/videos/transcript/get/?src=gh-video-to-text) |
| B站 | `bilibili.com/video/BV…`、纯 BV 号 | 视频字幕（UP 主上传的或 AI 字幕） | [$0.003](https://okdata.online/zh/apis/bilibili/videos/transcript/get/?src=gh-video-to-text) |
| 微博 | `weibo.com` 带视频的微博 | 语音识别 | [$0.044](https://okdata.online/zh/apis/weibo/videos/transcript/get/?src=gh-video-to-text) |
| 今日头条 | `toutiao.com/video/…` | 语音识别 | [$0.044](https://okdata.online/zh/apis/toutiao/videos/transcript/get/?src=gh-video-to-text) |
| 西瓜视频 | `ixigua.com/…` | 语音识别 | [$0.044](https://okdata.online/zh/apis/xigua/videos/transcript/get/?src=gh-video-to-text) |
| TikTok | `tiktok.com/@…/video/…`、`vm.tiktok.com` | 视频字幕 | [$0.002](https://okdata.online/zh/apis/tiktok/videos/transcript/get/?src=gh-video-to-text) |
| YouTube | `watch?v=`、`youtu.be`、Shorts | 视频字幕 | [$0.004](https://okdata.online/zh/apis/youtube/videos/transcript/get/?src=gh-video-to-text) |
| Instagram | `instagram.com/reel/…`、`/p/…`（2 分钟以内） | 视频字幕 | [$0.004](https://okdata.online/zh/apis/instagram/posts/transcript/get/?src=gh-video-to-text) |
| X | `x.com/…/status/…` 带视频的帖子 | 语音识别 | [$0.042](https://okdata.online/zh/apis/x/posts/transcript/get/?src=gh-video-to-text) |
| Reddit | `reddit.com/r/…/comments/…` 站内视频 | 视频字幕 | [$0.004](https://okdata.online/zh/apis/reddit/posts/transcript/get/?src=gh-video-to-text) |

所有平台都返回带时间的分段，五种格式都能出。

- 语音识别的平台支持 30 分钟以内的视频，更长的会被拒绝。同一个视频再查一次，直接返回已经转好的文字。
- 看字幕的平台（B站、TikTok、YouTube、Instagram、Reddit），视频本身没有字幕就拿不到，这种情况照常计一次费。
- 小红书只有视频笔记有文字，图文笔记没有。
- 微信视频号目前没有转文字的接口，给视频号链接会直接报错，不会调用。
- B站 `b23.tv` 短链请先在浏览器打开，复制带 BV 号的地址。

算个账：拆 100 条抖音视频是 $4.40，100 条小红书 $8.40，100 条 B站 $0.30。按次付费，不用订阅。价格以
[prices.json](https://github.com/okdataapi/okdata/blob/main/docs/prices.json) 为准。

## 说明

- 这是 [okdata](https://okdata.online/zh/?src=gh-video-to-text) 的示例项目，和抖音、小红书等平台都没有关系。脚本只调用 okdata 的接口。
- 尊重创作者：拿来学习、引用、做摘要，别把别人的文字稿整篇搬运。
- 在 AI 里用（Claude Code、Cursor 等）：接 okdata 的远程 MCP `https://api.okdata.online/mcp`，或者装
  [okdataapi/skills](https://github.com/okdataapi/skills) 里的 `okdata-transcripts`。
- 测试：`python3 -m unittest discover -s tests`（本地假服务器，不联网，不花钱）。
- 有问题、想加平台，欢迎提 issue。MIT 许可证。

---

## English

`video-to-text <link>` turns a Douyin, RedNote (Xiaohongshu), Kuaishou, Bilibili, Weibo, Toutiao, Xigua, TikTok,
YouTube, Instagram, X or Reddit video into text, SRT, VTT, Markdown with timestamps, or JSON. Paste a link or a whole
share text copied from the app; the platform is detected from the link. Several links or a file of links work too.
Data comes from the [okdata](https://okdata.online/?src=gh-video-to-text) social data API, paid per call: Douyin
$0.044 per video, RedNote $0.084, Bilibili $0.003, TikTok $0.002 (full table above). A new key comes with trial
credit. One Python file, standard library only, Python 3.9+, MIT.

```bash
export OKDATA_API_KEY=okd_...
video-to-text https://v.douyin.com/xxxxxx/ --format srt -o clip.srt
video-to-text -f links.txt --format md -o transcripts/
```
