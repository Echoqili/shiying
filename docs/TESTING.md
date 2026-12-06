# 测试说明

自动测试面向 Windows，使用合成媒体、本地 HTTP 服务、模拟 AI 接口与合成 Cookies 文件，不需要真实账号或 AI 额度。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

测试覆盖下载队列、取消和失败恢复、字幕容错、播放列表确认、DPAPI 密钥保护、Netscape Cookies 的解析/站点隔离/导入导出、YouTube 登录态取不到格式时的匿名回退、音频分段检查点与 H.264/AAC 兼容转换。浏览器测试需要安装 Microsoft Edge；媒体测试需要 `tools/` 下的 FFmpeg 和 ffprobe。

构建后可执行 `scripts/verify_packaged.py` 验证打包应用的界面、工作进程通信、下载、模拟 AI 协议、Netscape 导入，以及 YouTube JS 挑战求解器组件（EJS 脚本与内置 Node）是否完整。自动测试不验证真实 Qoder 或其他收费 AI 服务的账号权限。

`scripts/test_live_sites.py` 是手动联网测试入口，需要先构建 `dist/Shiying/Shiying.exe`。它会下载公开视频样本，并在本地生成报告，不在 CI 中执行。曾对 YouTube、Bilibili、TikTok 和登录后的抖音样本进行测试；网站策略、账号和具体视频会影响结果，样本成功不代表全站保证。

`scripts/verify_dedup_live.py` 手动验证按视频 id 去重的联网行为：第一轮真实下载，第二轮重复添加同一链接时必须直接命中本地文件，不得创建 downloader、不得联网、不得产生第二份文件。退出码 `0` 通过，`2` 表示站点仍在限流本机 IP（稍后重试即可），`1` 为真实失败。可加 `--keep` 保留下载目录以便人工检查。

`scripts/verify_session_only.py` 与 `scripts/find_age_restricted.py` 用于验证 YouTube 登录态是否真正生效：前者对比带会话与匿名解析同一条链接的结果，后者按关键词扫描或直接判定视频的 `age_limit`。用法、实测关键词命中率与排错说明见 [YOUTUBE-SESSION.md](YOUTUBE-SESSION.md)。
