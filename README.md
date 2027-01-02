<h1 align=center>SPECULUM-4399</h1>

> [!NOTE]
> 项目仅仅满足个人学习交流，不保证任何有效性。

## 特性
- 无需浏览器（只需本地 Flash Player Standalone）
- 无需账号（也可以玩造梦西游等需要账号的游戏）
- 自动嗅探下载游戏
- 更易携带的存档
- 游戏收藏打包：把下载到 `out\` 的全部 SWF/资源与项目的 Python/SWFUtil 动态注入工程一起保存为带 SHA256 校验的 ZIP
- 桌面启动器：扫描 `packs\` 里的收藏包，搜索、校验、解包缓存并一键启动游戏
- 链接启动：在启动器里粘贴 4399 游戏页面链接，自动解析、下载并构建动态注入环境后启动，启动过程中显示阶段进度条；每次游戏结束后自动更新该链接的最新收藏包（包含当前已加载的资源和存档）

### 已测试游戏
- [造梦西游3](https://www.4399.com/flash/zmhj.htm?g=3)
- [造梦西游2](https://www.4399.com/flash/zmhj.htm?g=2)
- [爆枪突击](https://www.4399.com/flash/130396.htm)
- [勇者之刃 信仰篇](https://www.4399.com/flash/yzzrhj.htm?g=2)

## 使用说明
- 初始化游戏
    ```shell
    py -3 main.py init <url>
    ```
- 启动游戏
    ```shell
    py -3 main.py run
    ```

## 收藏打包（防止游戏丢失）

项目里的 `init` 默认把游戏放到 `out\`，所以打包默认读取 `out\`。**压缩包不会写回 `out\`**；默认会在项目根目录新建 `packs\` 文件夹来存放：

```powershell
.\.venv\Scripts\python.exe pack_game.py --name "你的游戏"
```

也可以走主 CLI：

```powershell
.\.venv\Scripts\python.exe main.py pack --name "你的游戏"
```

如果 `out\` 里是当前游戏的全部 SWF 和资源，这样就会得到：

```text
packs\<名称>_存档_<时间戳>.zip
packs\<名称>_存档_<时间戳>.zip.sha256
```

默认输出目录固定是项目的 `packs\`；想放到别处用 `-o`。也可以打包其它文件夹（例如手动收集的一批 SWF）：

```powershell
.\.venv\Scripts\python.exe pack_game.py "D:\games\你的游戏" --name "你的游戏"
# 仍然默认输出到项目的 packs\；如果手动收集的文件夹在别处，也可以这样指定：
.\.venv\Scripts\python.exe pack_game.py "D:\games\你的游戏" --name "你的游戏" -o "D:\backup\packs"
```

`pack_game.py` 只依赖 Python 标准库，即使以后项目第三方依赖没有安装也能打包和校验。`--name` 省略时使用输入文件夹名（默认输入是 `out`）。如果输入文件夹里混有以前生成的 `*_存档_*.zip` 和对应 `.sha256`，它们会自动跳过，不会包套包。

归档目录：

```text
<游戏名>_存档_<时间戳>/
  game/                 你下载的原始游戏文件（递归收集，全部 SWF 都在这里）
  injection/            项目原生的 Python/SWFUtil 动态注入工程
  extra/                通过 --extra 手动加入的额外文件（如工具链）
  manifest.json         文件清单、大小、SHA256、来源、模式、启动方式（launch）
  checksums.sha256      标准 SHA256 校验文件
  verify_pack.py        自包含校验脚本，解压后可独立运行
  README_RESTORE.md     归档说明和恢复/使用步骤
```

注入内容范围：

- `injection/` 只包含这个项目**原有的动态注入链路**：`main.py`、`speculum/resolve_swf_url.py`、`speculum/swfutil.py`、`backends/`、`core/`、`external/`、`swfutil/` 源码与依赖（包括 `swfutil/libs/ffdec_lib.jar` 和构建好的 `out/swfutil/swfutil-1.0-jar-with-dependencies.jar`），以及 `requirements.txt`、`.env.example` 和 `LICENSE`
- 原版流程是：Python 调用 `main.py init` 下载/解包 → 编译通用 interceptor/loader → `swfutil` 把拦截器注入游戏副本 → `main.py run` 启动本地代理与 Flash Player 在运行时拦截；**不修改游戏 AS，也不重新编译游戏逻辑**
- 因此这个包里不会出现反编译的 `inner1_scripts`、`SniperStub.as`、`repack.py`、`extract_inner.py`、`stage_payload.bin`、静态改 AS 的工具链或调试/测试脚本
- 打包器也不会另外附加“已注入成品”；如果某份 SWF 本身就在 `out\` 或你给的游戏文件夹里，它会作为 `game/` 里的游戏文件原样保留

常用参数：

| 参数 | 作用 |
|---|---|
| `--game-only` | 只保存游戏目录，不附动态注入工程（纯游戏备份） |
| `--swf-only` | 游戏目录只收 `.swf`（默认会把同目录其它资源也收进去） |
| `--extra PATH` | 额外一起保存文件/目录到 `extra/`，例如本地工具链或 `.env`；可重复 |
| `--source-url URL` | 把原始页面/下载来源写进清单和归档说明 |
| `--note TEXT` | 把备注写进清单和归档说明 |
| `-o PATH` | 输出 ZIP 文件路径或输出目录；不写时默认是项目的 `packs\` |
| `--exclude PATTERN` | 排除游戏目录里的相对路径，支持通配符，可重复 |
| `--dry-run` | 只显示将打包的内容，不写文件 |
| `--force` | 覆盖已有 ZIP |

例如把本地工具链也一起保存：

```powershell
.\.venv\Scripts\python.exe pack_game.py "D:\games\你的游戏" `
  --extra "tools\jdk-11" --extra "tools\flex-sdk" `
  --extra "tools\ffdec" --extra "tools\flashplayer_32_sa.exe"
```

动态注入工程快照不会包含项目自身的 `.env`、`.venv`、`.git`、`__pycache__`、项目说明文档和打包脚本本身；游戏目录默认保留全部文件，只跳过 `.git`、`.venv`、`__pycache__`、`Thumbs.db`、`.DS_Store` 等常见环境/垃圾文件。第三方 JDK、Flex、FFDec、Flash Player 默认不打包，版本和用途会记录在 `manifest.json` 里，需要时用 `--extra` 明确加入。

归档完成后，解压并运行：

```powershell
python verify_pack.py
```

全部文件一致时会打印 `OK: ... files verified; manifest and checksums match.`；任意文件被改动、缺失或损坏都会列出问题并返回非零退出码。`pack_game.py` 写入归档后也会自动执行同样的内部校验。

## 桌面启动器

启动器用 PySide6 写的，界面依赖单独放在 `requirements-ui.txt`，不会改变注入工程自己的 `requirements.txt`。第一次使用先安装：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ui.txt
```

然后启动：

```powershell
.\.venv\Scripts\python.exe launcher.py
```

启动器默认行为：

- 扫描项目根目录的 `packs\`；也可以在界面里添加其它收藏目录
- 运行时缓存默认放项目根目录的 `runtime_cache\`；可在设置里改到别处
- 用户配置和扫描索引存在 `%APPDATA%\Speculum4399`（`launcher.json`、`library_index.json`）
- Flash Player 默认从项目 `.env` 的 `FLASH_PLAYER_PATH` 或 `tools\` 目录自动查找，也可以在设置里手动指定

能做的事：

- 读取包内 `manifest.json`（不整包解压），列出游戏名、打包时间、大小、SWF 数、是否带 Python/SWFUtil 动态注入工程
- 按名称/备注/来源即时搜索，按时间或大小排序，左侧按“全部 / 动态注入启动 / 直接启动 SWF / 需要选择 SWF”分组
- 后台做完整校验（ZIP 哈希与每个文件哈希），结果按 ZIP 的 SHA256 缓存，包被替换后自动失效
- 点“启动”时先校验，再解包到 `runtime_cache\<ZIP的SHA256>\` 并复用已准备好的缓存
- 显示运行状态与日志；可以停止当前运行的进程
- 收藏列表右上角有“链接启动”按钮，可以直接用 4399 游戏页面链接初始化并启动；该链接游戏结束后会自动打包进收藏库（详见下文）
- 查看包详情、打开归档所在位置、清理该包的缓存

支持的启动方式：

- **运行时包**：包里同时有 `game/game.json`、`game/Main.swf`、`game/Game.swf` 和 `injection/main.py` 时，按项目原有的 Python/SWFUtil 动态注入流程启动。启动器会把 `game/` 和 `injection/` 解到缓存目录，重写 `game.json` 里原机器的绝对路径，生成 `.env`，写入 Flash Player 信任路径，然后运行 `injection\main.py run`。不修改原 ZIP，也不静态改游戏 AS。
- **直接启动 SWF**：包里只有一个 SWF，或包里只有原始 SWF 没有运行时文件。启动器用配置好的 Flash Player 直接打开该 SWF。
- **多入口选择**：有多个 SWF 又没有运行时文件时，第一次启动会弹出入口列表让用户选，选择会被记住。
- 只有原始 SWF、没有初始化运行时的包，从收藏包启动时只做直接 SWF 启动；如果想用原项目的动态注入方式运行它，需要重新通过原始游戏页面链接初始化（见“通过链接启动”）。

打包器会在 `manifest.json` 写入可选的 `launch` 字段（`runtime` / `swf` / `choose` / `none`）。旧包没有这个字段时，启动器按同样的规则从文件名自动推断，因此旧的收藏包也能直接扫描和启动。

### 通过链接启动

收藏列表右上角有“链接启动”按钮。点击后粘贴 4399 游戏页面链接（例如 `https://www.4399.com/flash/130396.htm`），再点“启动游戏”，启动器会：

1. 在 `runtime_cache\links\<链接的SHA256前32位>\` 建立一个独立工作区，把项目原生的 Python/SWFUtil 动态注入工程复制进去
2. 在该工作区里调用原有命令 `main.py init <链接>`：用 Playwright 解析游戏页面、下载 SWF、用 SWFUtil/FFDec 处理、用 Flex 编译拦截器和 loader、注入并生成 `out\game.json`、`out\Main.swf`、`out\Game.swf`
3. 初始化成功后在该工作区调用 `main.py run`，启动本地代理和 Flash Player
4. 写入 `.link-ready.json` 标记；之后再启动同一链接会直接复用已准备好的环境，不重新下载
5. 游戏退出后（关闭游戏窗口、点击“停止游戏”，或在关闭启动器时停止游戏），自动把该工作区的运行文件和项目原生的 Python/SWFUtil 动态注入工程打成运行时收藏包，写入项目的 `packs\`，随后重新扫描收藏库并选中新包

初始化期间，收藏列表上方会显示阶段进度条和当前阶段（解析页面、下载 SWF、处理 SWF、编译拦截器、注入、编译 loader、写入配置、启动），启动成功后自动隐藏。

如果下载到的 SWF 本身就是游戏、没有 4399 的“外壳包内层”结构，`main.py init` 在提取外壳失败时会直接对这个 SWF 继续构建拦截器/loader 并注入，不再中止初始化。因此链接启动同时支持带外壳的 4399 SWF 和直接 SWF 两种形式。

loader 的模拟 4399 余额支持在 `game.json` 中用可选的 `balance` 字段覆盖（默认 20000）；累计充值和累计消费同步使用该值，所以 `balance` 设为 `900000000` 时游戏内点券为 9 亿、VIP 达到满级（累计充值 ≥ 50000）。没有设置 `balance` 的其它游戏保持原来的默认行为。

“重新下载并初始化”勾选项用于强制重新走一遍初始化流程；不勾选时，如果该链接还没有准备好的环境，也会自动初始化。最近一次使用的链接会被记住并预填在对话框里。

自动打包的规则：

- 包名优先取游戏页面标题（例如“植物大战外星人”），读取失败时回退为 `4399_<游戏ID>` 或 `链接游戏_<域名>`。归档清单会记录原始页面链接和“通过链接启动后自动打包”的备注。
- 归档内容：`game\` 是该链接工作区 `out\` 里的全部运行文件（包括 `game.json`、`Main.swf`、`Game.swf`、运行资源缓存 `out\cache` 和存档 `out\game_save.json`），`injection\` 是 25 个文件的项目原生 Python/SWFUtil 动态注入工程；启动方式自动识别为运行时包，之后可以在收藏库直接一键启动。
- **每个链接只保留最新一份自动打包**：每次游戏结束都会生成并校验一个新的带时间戳 ZIP，成功后再删除该链接上一份自动包（ZIP 和 `.sha256`），并顺带清理旧版本遗留的同链接重复自动包，然后刷新收藏库。旧版本的历史包不再保留。
- 4399 游戏常按需加载资源，不同会话会缓存不同文件；新包包含当时工作区 `out\` 里累积的全部运行文件、资源缓存和存档，因此始终保留最新、最全的状态，同时不会丢存档。手动打包的包或其它链接的包不会被删除。
- 自动打包在后台进行；新包生成成功并替换旧包后，收藏库自动刷新并选中最新包。失败时会弹出提示，**不会删除旧包**，工作区里的运行文件也不受影响。
- 关闭启动器时如果链接游戏仍在运行，会先停止游戏并同步完成自动打包；这时包名直接使用链接回退名（如 `4399_80257`），不再联网读取页面标题。

注意事项：

- 首次初始化需要网络连接、Java（`java` 在 PATH 中，或使用项目自带的 `tools\jdk-11`）、Flex SDK 和 Playwright Chromium。
- 启动器会自动识别项目自带的 `tools\ms-playwright`；Flex SDK 默认从 `.env` 的 `FLEX_PATH` 读取，也可以在“设置 → Flex SDK”里修改（`PLAYERGLOBAL_HOME` 同理）。如果页面解析或编译工具缺失，错误对话框会显示原因和最近的初始化日志。
- 初始化环境放在 `runtime_cache\links\` 下，不会写入项目的 `out\`；游戏结束后的自动打包会写入项目的 `packs\`，并新增一条收藏记录。
- 这条路线和原项目命令行一致：使用 `main.py init/run` 的 **Python/SWFUtil 动态注入** 流程，不静态修改游戏 AS，也不重新编译游戏逻辑。
- 链接启动和收藏包启动同一时间只能运行一个；停止按钮会结束整个游戏进程树（包括 `main.py run` 的代理和 Flash Player）。

## 注意事项

由于本地 Flash Player 的限制，你需要将当前目录添加信任。具体步骤如下：
```shell
set CWD=%CD%
echo %CWD% > %APPDATA%\Macromedia\Flash Player\#Security\FlashPlayerTrust\trust.cfg
```

## 构建

0. 首先确保已正确安装 Python3, Java, Apache Flex, Adobe Flash Player Standalone。
    - **需要 playerglobal.swc 为 32.0 版本**

1. 下载 [FFDec_lib](https://github.com/jindrapetrik/jpexs-decompiler/tree/master/libsrc/ffdec_lib)，并将 jar 文件放入 `swfutil/libs` 文件夹。

2. 构建 `swfutil.jar`
    ```shell
    cd swfutil
    mvn package
    ```


3. 安装 Python 依赖
    ```shell
    pip install -r requirements.txt
    ```

4. 安装 Playwright Chromium
    ```shell
    playwright install chromium
    ```

5. 参照 `.env.example` 创建 `.env` 文件，填写相关信息。

## 原生手柄支持（动态注入）

注入到 `Main.swf` 的 `speculum.gamepad.GamepadBridge` 直接使用 Flash Player 32 自带的
`flash.ui.GameInput` 读取 XInput 手柄（`AXIS_0..3`、`BUTTON_4..19`），无需 Python 进程、端口握手或本地 socket。
它每 8ms 轮询一次，并在共享舞台上合成 `KeyboardEvent`。游戏按 KeyboardEvent 或轮询键盘状态都能工作，
不依赖 Steam 映射。`KeyInjector` 会为短按保留至少 `minKeyHoldMs`（默认 50ms），避免快速点按落在 30fps 游戏帧之间。

注入层本身是通用的键盘事件适配器，不直接依赖具体游戏。游戏自己的改键表通过独立的
`IKeyProvider` 适配器接入：`gamepad.json` 中配置 `"gameKeyProvider": "nitrome"` 时，
`NitromeKeyProvider` 会读取 `com.nitrome.game.Key.custom`，自动跟随游戏内的当前键位。

当前《双刃战士》(Double Edged) 配置：

- 左摇杆 / 十字键 → 跟随游戏内角色1的移动键（兜底为 `W` `A` `S` `D`）
- A → 跟随攻击键（兜底为 `J`；按住或等文字显示完后也能推进主对话）
- B → 跟随跳跃键（兜底为 `K`）
- X → 同时按下当前“攻击 + 跳跃”键（特殊攻击）
- Y → `空格`（推进主对话；必须等当前行文字显示完，按住可逐行推进）
- Start → `Esc`，View → `Enter`，左摇杆按下 → `Esc`
- LB、RB、右摇杆按下及 LT/RT 未绑定

改键可以直接在游戏内完成；也可以编辑 `core/gamepad.json`（或运行目录的 `core/gamepad.json`）：
普通动作使用 `key`，同一动作需要同时按多个键时使用 `keys` 数组。手柄层与适配器编译进了 `Main.swf`，
旧存档包需要重新打包才会包含它。

诊断覆盖层默认开启（`"diag": true`），位于左上角，显示原生 `GameInput` 设备状态、轮询频率、已注入按键数、
当前按钮/摇杆值、当前按住的键、实际 A/B/X/Y 映射以及对话推进键。面板下方有 `[COPY LOG]` 和 `[MINIMIZE]`；
折叠后可用 `[EXPAND]` 展开。需要关闭时设 `"diag": false`。

运行日志由 `main.py run` 注入的本地接口自动写入运行目录中的 `out/gamepad-debug.log`，面板会显示该文件的
绝对路径和保存状态（`saved` / `save failed`）。日志记录会话启动、配置、设备连接、按键按下/释放和错误；
`COPY LOG` 可把内存中的完整日志复制到剪贴板。`SpeculumLoader` 还会捕获游戏未处理的错误并转发到面板，
相同错误按 `消息 + 堆栈` 去重计数，只会记录首次完整堆栈和后续计数，不再每帧刷屏。

对话按键补充：原版游戏的 `SpeechBubble.hide()` 只在当前行文字已经全部显示（`charCount >= 当前行长度`）
且气泡未在淡入/淡出时生效；一次按键推进一行，文字还在逐字显示时按键会被忽略。**按住 Y（或物理空格）
会在每行显示完后自动推进下一行，直到气泡淡出，但它不是瞬间跳过**。角色头顶的 `SpeechBubbleSmall`
小气泡是自动淡出的战斗台词，原版不支持、手柄也不会跳过它。这里的行为来自游戏代码，不是手柄映射失效。

完整实现思路、`GameInput` 控制 ID 对照、适配器扩展方式、打包与存档迁移说明见
[docs/gamepad-injection.md](docs/gamepad-injection.md)。

## 资源按需拉取

游戏通过注入层发出的资源请求由本地代理处理，策略是**本地优先、缺失回源**：

- `out/` 或 `out/cache/` 中已有的文件直接返回；
- 相对路径按游戏的 `baseurl` 拼成远端地址，绝对 `http(s)` 地址按原地址请求；
- 拉取成功后写入 `out/cache/`（跨域资源在 `out/cache/_remote/` 下），下次直接命中缓存；
- `file:///.../out/...` 路径会映射回远端同一相对路径，因此大型游戏不必一次性下载全部资源。

## 协议
除 `external` 文件夹下的文件外，其余文件均采用 [AGPL-3.0 协议](LICENSE) 进行许可。

## 其他
细节参考[这篇博文](https://blog.itsmygo.tech/posts/play-an-4399-flash-game-offline/)。

<p align=center></div><img src="ARCHITECTURE.png" style="width: 80%;"/></p>
