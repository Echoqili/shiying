拾影首个 Windows 公开发行版，支持 Windows 10/11 64 位。

## 下载与安装

- **推荐安装版**：下载 `Shiying-1.0.0-windows-x64-setup.exe`，双击安装，使用桌面快捷方式启动。默认安装到当前用户目录，无需管理员权限。
- **免安装版**：下载 `Shiying-1.0.0-windows-x64.zip`，右键「全部解压」，进入 `Shiying` 文件夹，双击 `Shiying.exe`。请保留 `_internal` 文件夹，不要在压缩包里运行。
- 无需安装 Python、Git 或 Node.js；包含 FFmpeg/ffprobe。
- `Source code` 是开发者源码，不是安装包。可使用 `SHA256SUMS.txt` 校验下载文件。

## 功能

- 基于 yt-dlp 下载视频、MP3 和字幕，多链接队列、播放列表确认、取消与重试。
- 米白色与深色主题，默认米白色。
- 抖音独立浏览器登录；YouTube 可同步正常 Firefox 的 YouTube 会话。
- 自动生成适合旧版 Windows Media Player 播放的 H.264/AAC 兼容 MP4。
- Qoder 账号总结、自定义兼容 Chat Completions 的 AI，以及语音转写配置。

## 使用说明

AI 功能需要自己的账号、API 配置及额度。抖音网页登录需要 Edge 或 Chrome；YouTube 会话同步需要 Firefox。登录和下载成功与具体网站、账号和视频有关。

安装包未进行代码签名，Windows 可能提示未知发布者。请核对本页发布者及校验值。设置保存在 `%LOCALAPPDATA%/Shiying`，升级和卸载保留个人数据。

本项目自己的代码采用 MIT 许可证，第三方组件遵循各自许可证；发行目录包含第三方声明和许可证。

## 验证

35 项源码自动测试和 GitHub Windows CI 均已通过。免安装程序与实际安装后的程序，均通过界面启动、工作进程、本地视频下载、模拟 AI 笔记、会话加密及原生 Windows 渲染的 6 项验证。安装与卸载返回正常；ZIP 完整性已校验。测试不消耗真实 AI 额度。
