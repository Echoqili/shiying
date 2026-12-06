# CI 门禁

仓库里有两种泄漏风险，性质不同，用两个脚本分开管：

| | 路径级 `check_workspace_hygiene.py` | 内容级 `scan_secrets.py` |
|---|---|---|
| 依据 | 固定路径白名单（`clean_workspace.py` 的 `sensitive` 组） | 文件内容结构 |
| 能发现 | `downloads/_edge-profile`、`downloads/_save_edge_session.py` | 改名后的 cookie jar、私钥、会话转储、`.env` |
| 扫描范围 | 工作区目录 | 会进仓库的文件（已跟踪 + 未被忽略的未跟踪） |
| 漏什么 | 换个文件名就看不见 | 单个 `SID=...`、base64 blob、SQLite 形态的 Cookies |

两者都不做删除，只判定。清理动作仍然由 `docs/CLEANUP.md` 那套脚本负责。

## 1. 在流水线里的位置

`ci.yml`（`Windows tests`，8 步）：

```yaml
      - name: Secret scan                       # 内容级，放在 Test 之前，泄漏几秒内就失败
        env:
          PYTHONIOENCODING: utf-8
        run: python scripts/scan_secrets.py

      - name: Test
        run: python -m unittest discover -s tests -v

      - name: Workspace hygiene                 # 路径级，放在 Test 之后，顺带验证收集逻辑
        env:
          PYTHONIOENCODING: utf-8
        run: python scripts/check_workspace_hygiene.py
```

顺序不是随手排的：

- 内容级放在 `Test` **之前**，文件里真有凭据时几秒内失败，不必先等完整测试跑完
- 路径级放在 `Test` **之后**，此时 `__pycache__`、`tests/.tmp` 已产生，正好证明收集逻辑对真实目录成立，而不是只在构造的 fixture 上通过

`release.yml`（`Build Windows release`，15 步）在 `Lint` 之后、`Test source` 之前也跑一次 `Secret scan`：CI 通过与打标签之间仍可能有新提交，不能让 cookie jar 被打进安装包。

## 2. 路径级：Workspace hygiene

`scripts/check_workspace_hygiene.py` 不重复实现任何清理逻辑，只消费 `clean_workspace.py --json`：

```bash
python scripts/clean_workspace.py --json > report.json          # {root, group, items}
python scripts/check_workspace_hygiene.py --input report.json    # 按同一规则判定
```

判定规则：

| 情况 | 退出码 | 效果 |
|---|---|---|
| 只有 safe / bulky 候选 | 0 | 通过，候选表写入 Job Summary |
| 出现 sensitive 组项 | 1 | **构建失败**，日志打 `::error title=凭据残留::` |
| 拿不到合法 JSON、字段缺失、分组未知 | 2 | 构建失败，说明 `--json` 契约被改坏 |

让凭据残留直接判失败而不是只告警，原因是：`downloads/_edge-profile` 一旦进入仓库，等于明文 Cookie 进了版本历史，事后清理的代价远高于当次构建红一次。

退出码 2 是额外加的。哪天有人改了 `--json` 的字段名，CI 应该报「契约不合法」，而不是在 YAML 里对着空字段继续往下走。

当前仓库跑出来是这样（`GITHUB_STEP_SUMMARY` 内容）：

```markdown
### 工作区清理候选

根目录：`D:\pyworkplace\downloadVideo`

| 分组 | 项数 | 体积 | 明细 |
|---|---:|---:|---|
| safe · 可完全再生 | 3 | 12.9 KB | `.pytest_cache`、`.ruff_cache`、`tests/.tmp` |
| bulky · 体积大 / 需重建 | 5 | 1.4 GB | `dist/Shiying`、`dist/release`、`downloads/douyin-verified`、`downloads/site-tests`、`downloads/douyin-test` |

合计 8 项，1.4 GB。
```

本地复现同样的判定：

```bash
.venv/Scripts/python.exe scripts/check_workspace_hygiene.py
GITHUB_STEP_SUMMARY=/tmp/summary.md .venv/Scripts/python.exe scripts/check_workspace_hygiene.py
```

摘要写入 `$GITHUB_STEP_SUMMARY`，本地没有该变量时只打到 stdout。`tests/test_check_workspace_hygiene.py` 7 项，覆盖三条退出路径、摘要渲染，以及 cp1252 控制台下的中文输出。

## 3. 内容级：Secret scan

`scripts/scan_secrets.py`，五条规则：

| 规则 | 判定条件 | 为什么这么定 |
|---|---|---|
| `cookie-jar` | 某行**整行等于** `# Netscape HTTP Cookie File`，且后续有 7 列制表符数据行（域名/标记/路径/是否加密/过期/名/值，标记必须是 TRUE/FALSE、过期必须是数字） | 只看「出现了这个关键字」会误杀源码；`verify_packaged.py` 和 `test_netscape.py` 都在造测试 cookie |
| `private-key` | 行首是 `-----BEGIN` 且含 `PRIVATE KEY-----` | 私钥头格式稳定，源码里的字符串会带引号 |
| `session-dump` | `.json` 能解析为对象，`cookies` 是数组且元素含 `name` + `value` | `{"cookies": true}` 这类配置不会命中 |
| `env-secret` | 文件名是 `.env` / `.env.*`（排除 `.example/.sample/.template/.dist`），存在键名含 SECRET/TOKEN/PASSWORD/COOKIE 且值长度 ≥ 8、不含占位符的赋值 | `API_TOKEN=changeme` 这种模板不该报 |
| `key-file` | 后缀 `.pem/.key/.p12/.pfx/.jks/.keystore`，或文件名 `id_rsa`/`id_ed25519`/`.netrc` | 加密后的私钥看不出内容，只能靠文件名 |

### 扫描范围为什么用 git

`git ls-files --cached --others --exclude-standard` 给出「已跟踪 + 未被忽略的未跟踪文件」，正好对应「迟早会进仓库」这个集合：

- 不会去啃 `.gitignore` 里的 `dist/`（847 MB 的 exe）、`.venv/`、`downloads/`，本仓库 67 个文件，秒级完成
- 也不会漏掉「还没 `git add`」的新文件 —— 这类才是最容易手滑提交的
- 非 git 目录（解压出来的源码包）退回遍历，按 `SKIP_DIRS` 跳过构建产物与 `.tmp` 测试临时目录

代价是**被 `.gitignore` 忽略的文件看不到**。`downloads/youtube-cookies.txt` 放在仓库里也扫不到，但它同样提交不上去，风险闭环。反过来，如果有人 `git add -f` 强行加进去，它就成了已跟踪文件，下一轮扫描立刻能看见。

### 输出与退出码

只报位置，**绝不回显命中内容** —— 否则 CI 日志本身就成了泄漏渠道，日志对协作者和 Actions 留存都可见。

```
扫描 67 个文件。
发现 1 处疑似凭据泄漏（只报位置，不打印命中内容）：

  tests/leak-jar.txt:1  Netscape Cookie 文件（头 + 制表符数据行）

::error title=凭据泄漏,file=tests/leak-jar.txt,line=1::Netscape Cookie 文件（头 + 制表符数据行）
```

`::error` 里的 `file` / `line` 会被 GitHub 渲染成 PR 的行内注解，评审时点一下就到出事那行。

退出码：0 未发现；1 发现；2 `--root` 不存在。`--json` 输出 `{root, scanned, findings}`。

本地自查：

```bash
.venv/Scripts/python.exe scripts/scan_secrets.py
.venv/Scripts/python.exe scripts/scan_secrets.py --root . --json
```

`tests/test_scan_secrets.py` 15 项，两头都压：真实 jar / 私钥 / 会话转储必须命中；源码里引用同样字面量、`{"cookies": true}`、`.env.example`、占位符、二进制、超限大文件必须不命中。

## 4. 合起来覆盖哪些场景

| 场景 | 拦得住的门禁 |
|---|---|
| `downloads/_edge-profile/` 整个目录进仓库 | 路径级（sensitive 组） |
| 改名成 `backup/mycookies.txt` 的 cookie jar | 内容级 `cookie-jar` |
| 未 `git add` 的新 `.env` 里带真 token | 内容级 `env-secret` |
| 误提交 `id_rsa` / `.pem` | 内容级 `key-file` |
| `videodesk/netscape.py` 里写着 `'# Netscape HTTP Cookie File'` | 不报（不是整行等于头，也没有 7 列数据行） |
| `{"cookies": true}` 的配置文件 | 不报（值不是含 `name`+`value` 的数组） |
| 源码字符串里粘一个 `SID=abc123` | **拦不住** |
| base64 编码后的 cookie 内容 | **拦不住** |
| 从 Edge profile 里拷出的 `Default/Cookies`（SQLite） | **拦不住**（路径级只在原目录名生效） |
| `.gitignore` 忽略目录里的 jar | 扫不到，但提交不上去 |

最后四条是设计边界，不是待修 bug。真要兜底，靠的是 `.gitignore` 加提交前自查。

## 5. 一个共同的坑：编码

GitHub 的 Windows runner 控制台默认 **cp1252**。脚本输出的中文会抛 `UnicodeEncodeError`，构建会因为编码而不是逻辑变红。

两个脚本都在自己内部处理，不把这件事交给 workflow：

1. 脚本启动时对 stdout/stderr 主动 `reconfigure(encoding='utf-8')`，拿不到 `reconfigure` 就静默跳过
2. workflow 里再设 `PYTHONIOENCODING: utf-8` 做冗余保险
3. `check_workspace_hygiene.py` 还要多一层：它调子进程跑 `clean_workspace.py --json`，必须显式传 `PYTHONIOENCODING=utf-8`，否则子进程按 cp1252 编码输出，父进程按 UTF-8 解码会炸

单测里各有一条用 `PYTHONIOENCODING=cp1252` 起子进程，专门盯住这个回归。

## 6. 本地一次跑完

```bash
.venv/Scripts/python.exe scripts/scan_secrets.py                    # 内容级
.venv/Scripts/python.exe scripts/check_workspace_hygiene.py         # 路径级
.venv/Scripts/python.exe -m pytest tests/test_scan_secrets.py tests/test_check_workspace_hygiene.py -q
```

三个都 exit 0 才算和 CI 等价。出现 `::error` 注解时，按提示的 `path:line` 去看对应文件，不要再把该文件内容贴进 Issue 或 PR 评论。

清理工作区本身的用法见 [CLEANUP.md](CLEANUP.md)。
