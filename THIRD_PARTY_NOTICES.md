# Third-party software

Shiying uses the following independent components. Their respective licenses apply to those components; license texts available in the installed packages are copied to `licenses/` during the build.

- yt-dlp: https://github.com/yt-dlp/yt-dlp — Unlicense; additional bundled components have their own licenses.
- yt-dlp-ejs: https://github.com/yt-dlp/ejs — Unlicense and bundled MIT/ISC components.
- PySide6 / Qt for Python: https://www.qt.io/qt-for-python — LGPLv3/GPL/commercial. Qt libraries are distributed as replaceable dynamic libraries. Licensing information: https://www.qt.io/licensing/open-source-lgpl-obligations and source releases: https://download.qt.io/official_releases/QtForPython/ . No Qt libraries are modified by this application.
- Qoder Agent SDK / Qoder CLI: https://docs.qoder.com/zh/cli/sdk/overview . See the SDK package license and Qoder service terms at https://qoder.com/product-service . Qoder is an external authenticated service; its credits and account permissions remain governed by Qoder.

### Qoder SDK 再分发条款（重要）

Qoder Agent SDK（含内置的 `qodercli` 运行时）不是开源软件。其许可为专有许可：`Copyright (c) 2026 Qoder`，使用受 Qoder Product Service Terms（https://qoder.com/product-service ）约束，随包许可文本见 `licenses/qoder-agent-sdk/`。

按该条款，Qoder 授予的是非独占、有限、不可转让、不可再许可、可撤销的使用权，并保留所有未明确授予的权利；条款同时禁止修改、创建衍生作品与反向工程。**这些条款没有授予将 SDK 或 CLI 随第三方应用再分发、捆绑或嵌入的权利。**

因此自 1.0.6 起，发行版**不再打包** Qoder Agent SDK 及其 `qodercli` 运行时（此前版本曾内置，约占体积 211 MB）。需要 Qoder 总结的用户可自行安装：

- 从源码运行并执行 `pip install qoder-agent-sdk`；
- 或在应用设置的“CLI 路径”中指向自己已安装的 `qodercli`；
- 仅使用“自定义 · 兼容 OpenAI 接口”时无需任何 Qoder 组件。

早期发行版（1.0.5 及更早）仍内含该运行时，请勿继续分发；如需保留旧版本，请先移除其中的 `qoder_agent_sdk` 目录。
- Requests and supporting Python packages: see `licenses/` and `DEPENDENCIES.txt`.
- Playwright: https://github.com/microsoft/playwright-python — Apache-2.0; uses the user's installed Edge/Chrome for user-driven login. Included driver notices remain in the Playwright package.
- Python: https://www.python.org/psf/license/ . PyInstaller: https://pyinstaller.org/en/stable/license.html .

## FFmpeg

The optional, unmodified shared GPL FFmpeg build used by the packaging script is obtained from https://github.com/yt-dlp/FFmpeg-Builds/releases/tag/latest . Build scripts and dependency source locations are available at https://github.com/yt-dlp/FFmpeg-Builds and the upstream source is https://ffmpeg.org/download.html .

The archive SHA256 and download URL used for this build are recorded in `tools/provenance.json`; the upstream GPL license is in `tools/LICENSE.txt`. The application invokes ffmpeg/ffprobe as separate executables. FFmpeg libraries remain replaceable in `tools/`. The executables' `-version` and `-buildconf` outputs identify their exact version and build configuration.

### FFmpeg 源码说明（GPLv3 第 6 条）

发行版内置的 FFmpeg 为未修改的官方构建，版本 `N-128251-g6d1bfd7609-20261031`，构建配置含 `--enable-gpl --enable-version3 --enable-shared`，因此适用 GNU GPL v3。许可全文随发行版一同分发：`Shiying/tools/LICENSE.txt`。

对应的完整源码可按以下任一方式获取：

- 构建脚本与依赖源码位置：https://github.com/yt-dlp/FFmpeg-Builds
- 上游源码：https://ffmpeg.org/download.html （git 提交 `6d1bfd7609`）
- 书面要约：自发行之日起至少三年内，通过本仓库 Issues 提出请求即可获得对应版本的完整源码。

发行版未对 FFmpeg 做任何修改，也未将其代码并入本项目源码；本项目自身源码仍为 MIT 许可。FFmpeg 以独立可执行文件形式调用，`tools/` 目录下的 FFmpeg 库可被替换为你自己的构建。

This source repository does not include third-party runtime binaries. The MIT license applies to this project’s own code, not to its dependencies. When redistributing packaged binaries, preserve these notices, review all included third-party licenses and supply any corresponding source required by the applicable license. Alternatively provide FFmpeg and Qoder externally through the application's configurable executable paths.

No Microsoft Windows fonts are distributed. The application uses fonts already installed on the user's system.
