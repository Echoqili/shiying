# 工作区清理脚本

`scripts/clean_workspace.py` 用来清掉项目里那些**删了不影响功能、留着白占磁盘**的东西：字节码缓存、构建中间产物、旧打包副本、发布用虚拟环境、实测样本。

默认只打印清单，一条 `rm` 都不执行。要删得自己加 `--apply`。

---

## 1. 快速开始

```bash
# 看清单（默认行为，绝对安全）
python scripts/clean_workspace.py

# 只看某一组
python scripts/clean_workspace.py --group bulky

# 删 safe 组，进回收站（可还原）
python scripts/clean_workspace.py --apply

# 删指定项，并抹掉回收站记录（真正释放磁盘）
python scripts/clean_workspace.py --apply --purge --only dist/Shiying-1.0.3-local-unverified
```

脚本用的是项目自己的 `.venv`：

```bash
.venv/Scripts/python.exe scripts/clean_workspace.py
```

---

## 2. 分组

候选不是靠扫描规则猜的，是硬编码在 `collect()` 里的白名单。三组故意拆开，因为它们的代价完全不同。

### safe —— 可完全再生

| 项目 | 说明 |
|---|---|
| `__pycache__/`（递归，跳过 `.venv`/`.cache`/`dist`/`build`/`tools`） | 导入时自动重建 |
| `.pytest_cache/`、`.ruff_cache/`、`tests/.tmp/` | 工具缓存 |
| `build/` | PyInstaller 中间产物，重新打包即生成 |
| `.cache/*.log`（34 个） | 历次构建日志 |
| `.cache/*.zip` | 已解压过的临时安装包（如 `ffmpeg.zip`） |
| `.cache/installer-output/`、`.cache/actionlint/`、`.cache/release-cloud/` | 构建/校验临时输出 |
| `.cache/diagnostic-*.dll` | 打包诊断用的 DLL 副本 |

删掉零成本，下次运行或重新打包自动回来。

### bulky —— 体积大，删了要重建

| 项目 | 代价 |
|---|---|
| `.cache/release-venv/`、`.cache/release312-venv/` | 发布虚拟环境，重建 3–5 分钟 |
| `dist/Shiying/` | 当前打包产物，删了 `verify_packaged.py` 无法直接跑 |
| `dist/Shiying-1.0.3-local-unverified/` | 上一轮未验证的副本 |
| `dist/release/` | 已发布版本的 zip + 安装器 + SHA256 |
| `downloads/site-tests/`、`douyin-test/`、`douyin-verified/` | 实测样本视频 |

### sensitive —— 含明文凭据

| 项目 | 风险 |
|---|---|
| `downloads/_edge-profile/` | Edge 调试 profile，含明文 Google Cookie |
| `downloads/_save_edge_session.py` | 一次性会话导出脚本，含账号相关信息 |

这一组必须额外加 `--yes`。即使写 `--group all`，未加 `--yes` 时也会**整批剔除**（打印告警后跳过），不会混在批量里被顺手删掉。

---

## 3. 参数

| 参数 | 作用 |
|---|---|
| `--group {safe,bulky,sensitive,all}` | 只处理某一组。列表模式默认 `all`，删除模式默认 `safe` |
| `--apply` | 真正执行删除。不加就是只读 |
| `--purge` | 配合 `--apply`：删完再抹掉回收站记录，真正释放磁盘（见第 5 节） |
| `--trash-only` | 只处理回收站里本工作区的残留记录，不碰任何现存文件。默认只列清单，加 `--apply` 才抹除（见第 5 节） |
| `--limit N` | 配合 `--trash-only --apply`：本轮最多抹除 N 条记录，按体积从大到小挑。用于分轮处理 |
| `--yes` | 删除 sensitive 组时必须显式给出 |
| `--only PATH` | 只处理点名路径，可重复。给了它就不再套用「`--apply` 默认 safe」的限制 |
| `--min-size BYTES` | 忽略小于该体积的项目，用于过滤日志碎片 |
| `--json` | 输出 JSON，便于接 CI（仅列表模式） |

退出码：`0` 正常，`1` 有项目删除失败（通常是被进程占用），`2` 参数被拒绝。

---

## 4. 安全边界

### 白名单保护

这些路径任何情况下都不碰，即使被误列进候选：

```
.git/  .venv/  videodesk/  tests/  scripts/
tools/  third_party/  assets/  licenses/  docs/
%LOCALAPPDATA%\Shiying          # 用户设置、会话、cookies
~/Downloads/拾影                 # 已下载的成品
```

例外是缓存目录：`__pycache__`、`.pytest_cache`、`.ruff_cache`、`.mypy_cache`、`.tmp` 即使嵌在受保护目录里也允许删 —— 否则 `videodesk/__pycache__` 永远清不掉。

### 路径校验

删除前逐项双重检查：

1. `inside(path)` —— 必须是工作区内部路径，且不能是工作区根
2. `protected(path)` —— 不命中白名单

不满足就 `SKIP` 并计入失败数，不会静默跳过。

### 凭据不进回收站

`sensitive` 组必须配 `--purge`。把含明文 Cookie 的目录扔进回收站等于没删 —— 它还能被还原、被其他程序扫到。

---

## 5. `--purge` 为什么要两步

普通 `--apply` 走 `send2trash`，文件移到回收站，可还原，但**磁盘没释放**。

问题在于：**本机（以及多数 Windows 沙箱环境）会把底层删除操作统一重定向到回收站**。也就是说，即使直接调 `shutil.rmtree`，文件也只是被搬进 `$Recycle.Bin`，空间照样占着。

实测证据：建一个 64 KB 探针目录，`shutil.rmtree` 之后立刻能在回收站里找到对应记录。

所以 `--purge` 做两件事：

1. 正常删除业务文件
2. **全部删完后**，扫描回收站，把匹配路径的 `$R`（数据）和 `$I`（索引）成对抹掉

只扫一遍回收站而不是逐项扫，一万六千条记录的回收站一次遍历约 40–60 秒（读 `$I` 加上统计 `$R` 体积），所以分轮处理时每轮都要付这笔开销。

输出会明确告诉你释放了多少：

```
回收站同步清理：抹掉 17 条记录，释放 4.7 MB
```

若回收站里找不到对应记录（可能已被系统或其他工具清掉），走 stderr 提示，不报错。

### 回收站记录怎么定位

Windows 10/11 的 `$I` 索引文件是二进制，布局如下：

| 偏移 | 长度 | 内容 |
|---|---|---|
| 0 | 8 | 版本号，v2 为 `02 00 ...`（**不是**字面 `$I`） |
| 8 | 8 | 原始大小 |
| 16 | 8 | 删除时间（FILETIME，1601-01-01 起的 100ns 数） |
| 24 | 4 | 文件名字符数 |
| 28 | `chars * 2` | UTF-16LE 原始完整路径 |

`$R` 是同目录下的同名数据，`$I000A32` 对应 `$R000A32`。

匹配规则是「路径相等，或以 `path/` 开头」—— 因为 `rmtree` 是逐文件删除，一个目录在回收站里可能是父目录骨架加一堆子文件条目。删除时按路径长度排序，**先删父目录**，避免留下没有 `$I` 的孤儿 `$R`（那种数据不显示在回收站界面，但照样占盘）。

### 只剩回收站残留时：`--trash-only`

有个绕不开的场景：残留对应的目录**早就从工作区消失了**，只剩回收站里的副本。

这时两条老路都走不通：

- `--only` 只认当前候选池里的路径，而 `collect()` 只收集磁盘上真实存在的目录，点不到名
- `--apply` 会顺带把现存的 `dist/`、`downloads/` 一起删掉，1.4 GB 重造代价很大

`--trash-only` 因此单独走一条支路：不读候选池，直接按工作区前缀匹配回收站记录，**不碰任何现存文件**。

```
# 只列清单，看清楚有哪些记录、多大、什么时候删的
python scripts/clean_workspace.py --trash-only

# 抹除（不可恢复）
python scripts/clean_workspace.py --trash-only --apply

# 环境单轮有删除限额时，分轮跑
python scripts/clean_workspace.py --trash-only --apply --limit 45
```

它和分组参数互斥：`--group`、`--only`、`--purge`、`--min-size`、`--yes` 一起给会直接 `exit 2`，而不是被静默忽略——否则容易误以为它也在管现存文件。

`--limit` 限制的是**记录条数**，不是记录内部的文件数；挑选时按体积从大到小，因为每轮操作数有限，先吃大的才划算。实测在 1.79 GB / 16296 条的残留上，前六轮分别释放 639.5、255.2、196.9、142.1、109.4、66.1 MB——尾部全是 20 KB 级的打包副本碎片，继续分轮就是纯亏。

> **统计陷阱**：按原始路径去重会把「同一路径被删过多次」折叠成一条，而每条记录各有一份独立的 `$R` 副本。用折叠口径统计，1.79 GB 会被算成 10.9 MB。`--trash-only` 按记录逐条统计，不做这层折叠。

---

## 6. 常见坑

**MSYS 会把反斜杠转成正斜杠。** 在 Git Bash 里写 `'D:\\pyworkplace'`，传进 Python 可能变成 `D://pyworkplace`。任何路径前缀比较都必须双向规范化：

```python
s.replace(chr(92), '/').lower()
```

第一版解析回收站时，因为这个过滤条件，16944 条记录一条都没匹配上。

**相对路径对不上绝对路径。** 回收站 `$I` 记的是绝对路径。`empty_trash_for` 内部对入参做了 `resolve()`，否则单独调用时永远匹配不上（CLI 主流程传的是绝对路径，所以端到端能过、函数级会静默失败）。

**删除重定向只对工作区路径生效。** `C:\...\Temp` 下的删除是直接生效的，不进回收站。所以沙箱放 `/tmp` 测不出这个行为，必须在工作区内造探针。

**`--group all` 不等于「什么都能删」。** 它仍然受 `--yes` 约束，sensitive 组会被整批剔除。

**文件被占用会 FAIL。** 删 `_edge-profile` 前先关掉用它的 Edge；脚本会打印 `FAIL` 并以退出码 1 结束，其余项继续处理。

---

## 7. 怎么验证

### 静态检查

```bash
ruff check scripts/clean_workspace.py
.venv/Scripts/python.exe -m pytest -q
```

### 回收站抹除是否真的生效

造一个工作区内的探针，删完查残留：

```python
import sys, shutil
from pathlib import Path
sys.path.insert(0, 'scripts')
from clean_workspace import empty_trash_for

probe = Path('D:/pyworkplace/downloadVideo/.trash_probe')
shutil.rmtree(probe, ignore_errors=True)
(probe / 'nested').mkdir(parents=True)
(probe / 'nested' / 'big.bin').write_bytes(b'x' * 2_000_000)

shutil.rmtree(probe)                    # 此时会进回收站
count, freed = empty_trash_for([probe])  # 真正抹掉
print(count, freed / 2**20, 'MB')
```

再用第 5 节的 `$I` 格式扫一遍回收站，搜探针名，应当为 0 条。

### 本次验证结果

| 层级 | 方法 | 结果 |
|---|---|---|
| 函数级 | 2 MB 探针 → `empty_trash_for` | 抹掉 1 条，释放 1.91 MB，残留 0 |
| 端到端 | `--apply --purge --only tests/.tmp` | 删目录 + 抹 17 条记录，释放 4.7 MB |
| 残留复查 | 扫 C/D/E 三盘 `$I` | 0 条 |
| 静态检查 | `ruff check` | All checks passed |
| 回归 | `pytest -q` | 117 passed + 40 subtests（含后续补充的单测与门禁测试） |

---

## 8. 接入 CI

工作区相关的防护拆成两个独立脚本，都已在流水线里生效。规则与排错不在本文展开，见 [CI-GATES.md](CI-GATES.md)。

| 脚本 | 拦什么 | 在哪一步 |
|---|---|---|
| `scripts/check_workspace_hygiene.py` | 路径级：消费 `clean_workspace.py --json`，出现 sensitive 组项即判失败 | `ci.yml` 的 `Test` 之后 |
| `scripts/scan_secrets.py` | 内容级：cookie jar、私钥、会话转储、`.env` | `ci.yml` 的 `Test` 之前；`release.yml` 的 `Lint` 之后 |

```bash
.venv/Scripts/python.exe scripts/check_workspace_hygiene.py   # 等价于 CI 的路径级那一步
.venv/Scripts/python.exe scripts/scan_secrets.py             # 等价于 CI 的内容级那一步
```

测试分别在 `tests/test_check_workspace_hygiene.py`（7 项）和 `tests/test_scan_secrets.py`（15 项）。两者的判定边界、覆盖矩阵，以及 Windows runner 的 cp1252 编码坑，全部写在 [CI-GATES.md](CI-GATES.md)。

---

## 9. 本次清理记录

工作区从 **4.9 GB 降到 2.1 GB**。

| 轮次 | 内容 | 账面 | 回收站真实占用 |
|---|---|---|---|
| 一 | safe 组 47 项：`installer-output` 252 MB、`ffmpeg.zip` 87 MB、`build/` 73 MB、`actionlint` 8.7 MB、34 个构建日志、各种 `__pycache__` | 424 MB | — |
| 二 | `dist/Shiying-1.0.3-local-unverified` 756 MB、`.cache/release-venv` 639 MB、`.cache/release312-venv` 635 MB | 2.0 GB | — |
| 三 | `downloads/_edge-profile`（含明文 Cookie） | 432 MB | — |
| 四 | 从回收站抹掉前三轮的全部 `$R`/`$I` | — | 释放 2463.9 MB |
| 五 | `downloads/_save_edge_session.py`（配套 profile 已删，已作废） | 2.4 KB | 就地抹除 |

账面合计约 2.8 GB，与「4.9 GB → 2.1 GB」的差值吻合。第四轮的真实占用低于账面，是因为回收站同时存有父目录骨架和逐文件条目，父目录那一份已包含子项，不能重复计入。

删前校验了凭据安全：`%LOCALAPPDATA%\Shiying\youtube-cookies.txt` 有 21 条 cookie，`SID`/`HSID`/`SSID`/`APISID`/`SAPISID`/`LOGIN_INFO`/`__Secure-1PSID`/`__Secure-3PSID` 齐全。删完复验 `session_status`：YouTube 23 条、抖音 65 条，会话仍可用。

### 保留项

| 项目 | 体积 | 原因 |
|---|---|---|
| `dist/Shiying/` | 847 MB | 当前产物，`verify_packaged.py` 依赖 |
| `dist/release/` | 588 MB | 1.0.0 唯一发布存档 |
| `tools/` | 185 MB | ffmpeg/ffprobe 运行时依赖 |
| `.venv/` | 459 MB | 开发与测试环境 |
| `licenses/` | 762 KB | 打包合规材料 |
| 三个实测样本 | 25 MB | 一次性验证素材 |

---

## 10. 已知限制

**回收站里还有本工作区的历史残留约 7.6 GB。** 这些是 12-02、12-03 那几轮构建留下的（旧的 `dist/`、`build/`、venv），不是本次清理产生的。脚本不会自动碰它们，需要单独指定路径或用 `empty_trash_for` 处理。

**单元测试已补齐。** `tests/test_clean_workspace.py` 24 项，覆盖候选收集（分组归属、`__pycache__` 折叠、受保护目录不被遍历）、删除前守卫（`inside` / `protected`）、CLI 分支（`--purge` 缺 `--apply`、`--only` 点名、`--min-size`、`--json`、凭据需 `--yes`）以及回收站抹除（`_parse_index` 格式解析、父子记录去重计数）。测试用 `CLEAN_WS_ROOT` 指向临时目录导入脚本副本，不碰真实工作区，回收站内容用假记录注入而不真扫盘 —— 真扫一次约 27 秒，且结果依赖本机状态。

**`--purge` 依赖 `$I` 格式。** 未来 Windows 改动回收站索引格式，解析会失效。当前的处理是解析失败就跳过该条，不会误删，但会造成「抹掉 0 条记录」的假成功。届时看输出里的条数即可判断。
