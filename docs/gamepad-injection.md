# 手柄动态注入实现说明

本文记录当前“原生手柄 → 键盘事件”注入方案的最终实现，供后续维护、移植到其他游戏、排查问题和继续优化时参考。

> 结论先行：**Flash Player 32 自带 `flash.ui.GameInput`，可以直接读取 XInput 手柄。**
> 当前实现完全在注入的 ActionScript 中轮询手柄，不再经过 Python、TCP、socket 或端口握手。
> 之前旧代码注释里“Flash Player 没有 Gamepad API”的说法是错误的。

## 1. 整体目标

在不修改游戏自身逻辑、不反编译重写游戏代码的前提下，让 Flash 游戏把手柄当键盘用：

1. 手柄物理输入由 Flash Player 的原生 `GameInput` API 读取。
2. 注入到 `Main.swf` 的 `GamepadBridge` 把物理按键翻译成逻辑动作（移动、攻击、跳跃、特殊攻击等）。
3. `KeyInjector` 在共享舞台上合成 `KeyboardEvent`（可伪造 `keyCode`）。
4. 游戏自己的键盘处理逻辑收到这些事件，更新按键状态：
   - 监听 `KeyboardEvent.KEY_DOWN/KEY_UP` 的游戏会直接收到事件；
   - 轮询键盘状态的游戏（如双刃战士的 `com.nitrome.game.Key`）会从自己的 `keysDown` 表里看到按键变化。
5. 对支持的游戏，用 `IKeyProvider` 适配器读取游戏内当前的改键表，自动跟随玩家改键。

这种方式不是系统级键盘模拟，不依赖 Steam 映射，也不会干扰其他窗口；它只影响注入后的这个 Flash 游戏。

## 2. 运行时数据流

```text
启动器 / main.py run
  │  写入 out/gamepad.json（复制 core/gamepad.json 模板）
  ▼
Flash Player 32  ──►  out/Main.swf（SpeculumLoader）
                         │
                         ├─ 读取 out/game.json
                         ├─ 加载注入后的 out/Game.swf
                         │     ApplicationDomain.currentDomain
                         │     （与 Main.swf 共享舞台和 KeyboardEvent 类型）
                         └─ onLoadComplete()
                               └─ startGamepad()
                                     └─ new GamepadBridge().attach(stage)
                                           ├─ 读取 out/gamepad.json
                                           ├─ 创建 flash.ui.GameInput 实例
                                           ├─ DEVICE_ADDED / DEVICE_REMOVED 监听
                                           ├─ 每 8ms Timer 轮询一次
                                           │     ├─ 读 AXIS_0/1 与 BUTTON_4..19
                                           │     ├─ NitromeKeyProvider 同步游戏内改键
                                           │     ├─ InputActions 生成逻辑动作 → 键码列表
                                           │     └─ KeyInjector 合成 KEY_DOWN/KEY_UP
                                           │            └─ stage.dispatchEvent(...)
                                           │                   ▼
                                           │         游戏 com.nitrome.game.Key
                                           │         keysDown[] 更新
                                           │                   ▼
                                           │         游戏每帧 customDown() 读取
                                           └─ 诊断覆盖层（仅 diag=true 时创建）
```

从用户视角：**手柄按钮 → Flash 原生 `GameInput` → 注入层合成键盘事件 → 游戏原键盘逻辑**。

## 3. 为什么放弃 Python TCP 桥

早期实现链路是：

```text
Python ctypes XInput（120Hz）
  → 14 字节 TCP 帧
  → Flash Socket/ProgressEvent
  → GamepadInput 解析
  → KeyInjector 合成键盘事件
```

这条链路能跑通，但实际游戏体验很差：明显延迟、快速点按 A 时常丢失、推摇杆响应慢且时灵时不灵。原因包括：

- 多了 Python 进程、本机 TCP、Flash Socket 事件三层异步链路；
- 后台/非前台窗口下 Flash 的 Timer 和 Socket 事件可能被节流；
- 一次 socket 读取可能包含多帧，旧 `GamepadInput.feed()` 只取最终状态，快速“按下+松开”会被整段吞掉；
- 一次 socket 回调里 `pumpKeys()` 在整批帧之后才执行，进一步放大丢按键问题；
- 即使后来加入逐帧处理、短按 50ms 保持、120Hz 轮询等补丁，链路本身仍不够直接。

最终确认 Flash Player 32 支持 `flash.ui.GameInput` 后，直接删除了 Python 桥：

- `speculum/bridge_server.py`、`speculum/xinput.py` 不再运行，也不进入新的存档包；
- `main.py run` 不再启动桥、不再生成 `gamepad.port`；
- `Main.swf` 自己用 `GameInput` 轮询，延迟只取决于轮询间隔和游戏帧率；
- 旧的 `GamepadInput.as` 和配置里的 `host`/`port`/`portFile` 字段属于已停用方案，当前运行不使用，可在后续清理。

> 不要为了“通用性”重新引入 socket 桥作为主路径。只有目标 Flash Player 不支持 `GameInput` 时，才考虑保留一个单独的可选回退方案。

## 4. 已验证的 `GameInput` 行为

验证环境：本项目使用的 `flashplayer_32_sa_debug.exe`（Flash Player 32），Flex SDK 4.16.1，目标 `-target-player=32.0`。

探针实测结果：

- `GameInput.isSupported == true`
- 设备：`Xbox 360 Controller (XInput STANDARD GAMEPAD)`
- 虽然物理手柄是 Xbox Series X，Windows 的 XInput 兼容层仍以该名称暴露，这是正常的。
- 设备有 20 个 `GameInputControl`：`AXIS_0..AXIS_3`、`BUTTON_4..BUTTON_19`。
- `GameInput.numDevices` 刚启动时可能为 `0`；构造 `new GameInput()` 实例并注册 `GameInputEvent.DEVICE_ADDED` 后，设备通常很快异步出现。
- 选中设备后必须设置 `device.enabled = true`，否则设备不会正常更新值。
- 某些环境下设备需要游戏窗口获得焦点或玩家按一下按钮才会被枚举；`GamepadBridge` 会在 `onTick` 中持续 `scanDevices()`，设备移除后也会恢复等待并重新扫描。

### 4.1 控制 ID 对照表（XInput 手柄）

| 控件 ID | 物理输入 | 当前处理的逻辑动作 |
|---|---|---|---|
| `AXIS_0` | 左摇杆 X（-1 左，+1 右） | left / right |
| `AXIS_1` | 左摇杆 Y（+1 上，-1 下） | up / down |
| `AXIS_2` | 右摇杆 X | 未映射 |
| `AXIS_3` | 右摇杆 Y | 未映射 |
| `BUTTON_4` | A | attack |
| `BUTTON_5` | B | skill1 |
| `BUTTON_6` | X | skill2（双刃战士里是特殊攻击） |
| `BUTTON_7` | Y | skill3（双刃战士里是跳过对话/空格） |
| `BUTTON_8` | LB | skill4 |
| `BUTTON_9` | RB | skill5 |
| `BUTTON_10` | LT | 未映射（当前代码没有使用） |
| `BUTTON_11` | RT | 未映射（当前代码没有使用） |
| `BUTTON_12` | Back / View | start（动作名，映射为 Enter） |
| `BUTTON_13` | Start / Menu | skill6（动作名，映射为 Esc） |
| `BUTTON_14` | 左摇杆按下 L3 | back / swap |
| `BUTTON_15` | 右摇杆按下 R3 | pick |
| `BUTTON_16` | 十字键上 | up |
| `BUTTON_17` | 十字键下 | down |
| `BUTTON_18` | 十字键左 | left |
| `BUTTON_19` | 十字键右 | right |

注意动作名和物理键位的对应关系写在 `GamepadBridge.pumpKeys()` 的 `actions.dispatch(...)` 对象里，是**固定物理布局**；`gamepad.json` 的 `mapping` 只负责把逻辑动作映射到键盘键。

## 5. 代码文件职责

### 5.1 `core/speculum/loader/SpeculumLoader.as`

启动器外壳（`Main.swf`）的文档类。关键顺序：

1. 读取 `game.json`；
2. 用 `ApplicationDomain.currentDomain` 加载游戏 SWF，使 `Main.swf` 与 `Game.swf` 共享类型、舞台和事件；
3. `addChild(game)` 后调用 `startGamepad()`；
4. `startGamepad()` 中 `new GamepadBridge()` 并 `attach(stage)`，包在 `try/catch` 里，保证手柄层出错不会导致游戏启动失败；
5. 将 `gamepad` 保存为公开成员，避免被 GC。

### 5.2 `core/speculum/gamepad/GamepadBridge.as`

当前核心（原生 `GameInput` 版本，`VERSION = "0.2.0-native"`）。负责：

- 创建 `GameInput` 实例并监听 `DEVICE_ADDED` / `DEVICE_REMOVED`；
- 选择第一个可用设备，设置 `enabled = true`，建立按 `control.id` 索引的查找表；
- 异步加载 `gamepad.json`，解析失败时使用内置兜底映射；
- `Timer` 每 `config.pollIntervalMs`（默认 8ms）轮询一次：
  - 读取左摇杆和十字键；
  - 读取 A/B/X/Y/LB/RB/View/Start/L3/R3；
  - 通过 `NitromeKeyProvider` 或静态配置解析键码；
  - 调用 `InputActions.dispatch()` 和 `KeyInjector.flush()`；
- 维护诊断覆盖层（默认不创建）；
- 设备移除时释放所有合成按键并重新扫描。

关键注意点：

- **配置异步加载**：构造函数先 `applyConfig()`（默认配置），加载完成后再 `applyConfig()` 一次；
- **`diag` 默认必须为 `false`**：否则在配置加载前可能提前创建覆盖层，之后即使配置为 `diag=false` 也会残留旧调试框（这是实际踩过的坑）；
- **`pollIntervalMs`**：Timer 在 `attach()` 时创建，默认 8ms。如果后续有人把配置改得不是 8ms，需要确保配置在 `attach` 前已加载或让 `applyConfig` 重建 Timer；
- **无网络、无 socket**：不要再往这个类里加 TCP/端口逻辑。

### 5.3 `core/speculum/gamepad/GamepadConfig.as`

负责解析 `gamepad.json`，保存：

- 动作 → 键码列表（`keyLists`）和首键码兼容字段（`keys`）；
- 每个动作是否自动重复（`repeats`）；
- 显示名称（`names`，供诊断层显示）；
- 运行参数（阈值、诊断、短按保持、Provider 选择等）。

支持两种映射格式：

```json
"attack": { "key": "j" }
```

```json
"skill2": { "keys": ["j", "k"] }
```

`key` / `keys` 里的键名由 `EKey.resolve()` 解析，支持：

- 字母：`a`..`z`（大小写不敏感，也接受单字符）；
- 命名键：`space`、`enter`、`escape`、`left`、`right`、`up`、`down`、`comma`、`period`、`shift`、`ctrl`、`alt`、`f1`..`f15` 等；
- 数字键码（例如 `74`）。

`overrideKeyCodes(action, codes)` 允许 Provider 在运行时替换某个动作的按键列表，不触碰其他配置。

`DEFAULT_MAPPING` 是 `gamepad.json` 丢失时的兜底，当前是双刃战士玩家 1 的 `WASD + J/K` 版本。

> `host`、`port`、`portFile` 是旧 Python socket 桥留下的字段，原生 `GameInput` 版本不使用。可在未来版本清理。

### 5.4 `core/speculum/gamepad/InputActions.as`

把“逻辑动作是否按下”转换为键码级操作：

- `dispatch(sink, direction, attacks)`：按固定顺序 press/release；
- `_held` 以**动作名**为键，值为按下时使用的键码数组；
- 按键通过 `sink.acquire(code, repeat)` / `sink.relinquish(code)` 引用计数，多个动作映射到同一个键时不会互相提前释放；
- 支持一个动作同时按下多个键（`skill2: {"keys": ["j","k"]}`）。

方向动作先于攻击动作处理；对大多数轮询型游戏顺序不敏感，但对某些在每次 KEY_DOWN 后立即重算按键掩码的游戏很重要，修改顺序前先确认目标游戏逻辑。

### 5.5 `core/speculum/gamepad/KeyInjector.as`

合成键盘事件的核心：

- 构造 `InjectedKeyEvent` 并通过 `stage.dispatchEvent()` 派发；
- 用 `_refs` 做键码引用计数；
- `flush()` 负责：
  - 自动重复（`repeat=true` 时的后续 KEY_DOWN）；
  - **延迟释放**：按下到松开不足 `_minHoldMs`（默认 50ms）时，不立刻 KEY_UP，而是把键保持到至少 50ms 后，由下一次 `flush()` 发出 KEY_UP；
- `setMinHold(ms)` 由 `GamepadBridge.applyConfig()` 设置 `config.minKeyHoldMs`；
- `releaseAll()` 在设备断开时立即释放所有键；
- `injectedCount` 供诊断层显示。

短按保持的原因：游戏通常 30fps 轮询键盘状态，若玩家点按 A 的时间短于一帧，KEY_DOWN/KEY_UP 可能在两个游戏帧之间发生，游戏从未看到按下状态。最短 50ms 保证至少被一次游戏帧轮询到，同时不会让正常有意的短按变成明显长按（正常按键超过 50ms 时按原释放时间走）。

### 5.6 `core/speculum/gamepad/InjectedKeyEvent.as`

`KeyboardEvent` 的 `keyCode` 是只读 getter，普通子类无法直接改。该类是 `dynamic` 子类，通过给实例添加同名自有属性遮蔽 getter，让游戏读到伪造的 `keyCode`。

### 5.7 `EKey.as` / `IKeySink.as` / `IKeyProvider.as` / `NitromeKeyProvider.as`

- `EKey`：键名 ↔ Flash keyCode 解析/显示；
- `IKeySink`：`InputActions` 驱动按键注入的最小接口，便于单元测试；
- `IKeyProvider`：游戏引擎键位适配器接口；
- `NitromeKeyProvider`：Nitrome 游戏适配器，见下节。

### 5.8 `main.py`

当前 `run`：

1. 检查 `out/game.json`、`FLASH_PLAYER_PATH`；
2. `write_gamepad_config(out)` 把仓库/注入快照的 `core/gamepad.json` 复制为运行目录 `out/gamepad.json`；
3. 启动本地资源代理 `SpeculumServer`；
4. 启动 Flash Player 运行 `out/Main.swf`。

不再启动 `GamepadBridge` 的 Python 版本，也不再写 `gamepad.port`。如果以后从别的入口启动游戏，也必须保证 `out/gamepad.json` 存在或使用内置默认映射。

### 5.9 `speculum/archive.py`

`INJECTION_FILES` / `INJECTION_DIRS` 决定存档包里会带走哪些运行时文件。`core/` 目录（包含 `speculum/gamepad/*.as`、`core/gamepad.json`）会整体进入 `injection/` 快照；`main.py`、`backends/`、`speculum/swfutil.py` 等按列表复制。

旧 Python 桥的 `speculum/bridge_server.py`、`speculum/xinput.py` 已不在清单里，也不要再加入。

### 5.10 遗留文件说明

- `core/speculum/gamepad/GamepadInput.as`：旧 socket 14 字节帧解析器，当前原生 `GameInput` 版本不引用，可安全删除；
- `GamepadConfig` 的 `host` / `port` / `portFile`：旧 socket 桥遗留字段，配置里即使保留也不会影响原生轮询；
- `tests/test_gamepad_bridge.py`、`speculum/bridge_server.py`、`speculum/xinput.py` 已在原生版本中删除。

## 6. `core/gamepad.json` 配置参考

运行时 `main.py run` 会把它复制到 `out/gamepad.json`，注入层通过相对 URL `gamepad.json` 读取。修改这个文件本身不需要重新编译 SWF，但**打包后的存档包需要重新打包**才会带上新的 `core/gamepad.json`。

| 字段 | 默认 | 说明 |
|---|---|---|
| `enabled` | `true` | 是否启用手柄层 |
| `pollIntervalMs` | `8` | `GameInput` 轮询 Timer 间隔（ms）。一般保持 8~16 |
| `diag` | `false` | 是否显示诊断覆盖层 |
| `diagKeys` | `false` | 诊断覆盖层额外列出所有动作的键码映射，并开启 trace 按键日志 |
| `diagMinimized` | `false` | 诊断覆盖层初始是否折叠成一行（点击仍可切换） |
| `minKeyHoldMs` | `50` | 合成按键最短保持时间，避免 30fps 游戏漏掉短按 |
| `stickThreshold` | `7000` | 左摇杆触发阈值。原生 `GameInput` 输出 -1..1；代码兼容旧 XInput 原始值：大于 1 时会除以 32768。建议用 0.15~0.25 或对应原始值 |
| `padStickThreshold` | `16000` | 仅 `cardinalOnlyDiagonals=true` 时用于判断斜向“强推” |
| `cardinalOnlyDiagonals` | `false` | 是否启用旧 zmxy3 的“斜向只取主轴”行为。双刃战士应保持 false，允许斜向同时按两个方向键 |
| `repeat.initialDelayMs` | `400` | 自动重复首次延迟 |
| `repeat.intervalMs` | `45` | 自动重复间隔 |
| `mapping` | 见下 | 逻辑动作 → 键盘键 |
| `gameKeyProvider` | `"nitrome"`（配置中） | 可选游戏键位适配器；`""` 表示只用静态映射 |
| `gameKeyClass` | `"com.nitrome.game.Key"` | Provider 动态读取的类名 |
| `gameKeyPlayer` | `1` | Provider 读取玩家 1 或玩家 2 的键位（Nitrome 布局：P1 偏移 0，P2 偏移 6） |

### 6.1 逻辑动作 → 物理手柄

由 `GamepadBridge.pumpKeys()` 固定定义：

| 逻辑动作 | 物理手柄 |
|---|---|
| `left/right/up/down` | 左摇杆 + 十字键 |
| `attack` | A（BUTTON_4） |
| `skill1` | B（BUTTON_5） |
| `skill2` | X（BUTTON_6） |
| `skill3` | Y（BUTTON_7） |
| `skill4` | LB（BUTTON_8） |
| `skill5` | RB（BUTTON_9） |
| `skill6` | Start（BUTTON_13） |
| `start` | Back / View（BUTTON_12） |
| `back` / `swap` | L3（BUTTON_14） |
| `pick` | R3（BUTTON_15） |

LT/RT（BUTTON_10/11）目前未在 `GamepadBridge.pumpKeys()` 的动作对象中使用；如果以后要映射，可把它们加入某个动作（或新增动作名）并在 `apply()` 里接入物理按钮。

### 6.2 当前双刃战士配置

`gameKeyProvider: "nitrome"` 时会优先读取游戏内 `Key.custom`，所以下面的 `mapping` 主要是兜底/诊断显示：

- `left/right/up/down` → 兜底 `a/d/w/s`；
- `attack` → 兜底 `j`（A 按钮）；
- `skill1` → 兜底 `k`（B 按钮）；
- `skill2` → 兜底 `["j","k"]`（X 按钮，同时按攻击+跳跃 = 特殊攻击）；
- `skill3` → `space`（Y 按钮，跳过对话）；
- `skill6` → `escape`（Start 菜单键）；
- `start` → `enter`（View 返回键）；
- `back` → `escape`（L3）。

> 实际游戏内按键可能与玩家口头描述不同。我们实测旧存档里角色 1 的 `custom_keys` 实际为 `W,S,A,D,G,H`（G/H 攻击跳跃），而不是 `J,K`。不要猜存档内容，以游戏实际 `Key.custom` 为准；适配器会读取它，诊断层 `map`/`held` 也能直接看到实际发送的键。

## 7. 通用键位适配器 `IKeyProvider`

为了不让核心注入层绑定具体游戏，`GamepadBridge` 只认识 `IKeyProvider` 接口：

```as3
public interface IKeyProvider {
    function sync(config:GamepadConfig):void;
}
```

### 7.1 `NitromeKeyProvider`

面向所有使用 `com.nitrome.game.Key` 的 Nitrome 游戏（双刃战士就是）：

- 通过 `getDefinitionByName(className)` 动态获取类，不编译期依赖游戏类；
- 读取静态 `Key.custom` 数组；
- 玩家 1：数组索引 0..5 分别是 `up, down, left, right, attack, jump`；
- 玩家 2：偏移 6，即 6..11；
- 将 `left/right/up/down` 映射到 `overrideKeyCodes()`，`attack` 映射到 custom[4]，`skill1` 映射到 custom[5]，`skill2` 映射到 `[attack, jump]`；
- 每 tick `sync()`，但只在实际值变化时调用 `overrideKeyCodes()`，避免无谓的对象分配；
- 游戏类尚未加载时会捕获 `Error` 并在下一 tick 重试；
- 如果找不到类/数组长度不足，就保持静态 `mapping` 兜底。

### 7.2 添加新游戏适配器

1. 新建 `core/speculum/gamepad/XxxKeyProvider.as`，实现 `IKeyProvider`；
2. 在 `GamepadBridge.configureKeyProvider()` 中增加一个 `providerName` 分支；
3. 在 `GamepadConfig` 增加需要的配置字段（若现有通用字段不够）；
4. 在 `core/gamepad.json` 配置新的 `gameKeyProvider`；
5. 关键原则：
   - 适配器只读游戏公开的键位状态（或通过动态反射访问），不要让 `GamepadBridge` 直接 import 游戏类；
   - 只在键位变化时覆盖配置；
   - 失败必须静默回退到静态 `mapping`；
   - 同时考虑玩家 1/玩家 2 或不同游戏键位数组布局的差异。

## 8. 诊断覆盖层与日志

### 8.1 覆盖层

默认 `diag: false`，不创建任何 UI。需要时在运行目录的 `out/gamepad.json`（或源 `core/gamepad.json`）中设：

```json
"diag": true,
"diagMinimized": false,
"diagKeys": false
```

行为：

- 仅当配置加载完成且 `stageNow` 存在时才创建，避免启动早期残留旧框；
- 点击覆盖层可在**展开/折叠**间切换；
- 折叠态：一行 `[gamepad] ON/OFF xxHz | click to expand`；
- 展开态显示：
  - 原生 `GameInput` 设备状态/名称；
  - 实际轮询 Hz、tick 数、已注入按键事件数；
  - 当前按下的手柄按钮（A/B/X/Y/LB/RB/View/Start/L3/R3）；
  - 左摇杆 X/Y 值；
  - 当前 `InputActions` 逻辑按住的键（`held`）；
  - 当前 A/B/X/Y 实际发送的键映射；
- `diagKeys: true` 时额外显示 `DIAG_ACTIONS` 每一项的键码，并输出按键 trace。

### 8.2 日志

Flash 调试版可以通过 `%USERPROFILE%\mm.cfg` 打开 trace 日志：

```ini
TraceOutputFileEnable=1
ErrorReportingEnable=1
MaxWarningsAndErrors=5000
SuppressDebuggerExceptionDialogs=1
```

正常启动应可在 `%APPDATA%\Macromedia\Flash Player\Logs\flashlog.txt` 看到：

```text
[gamepad] native GameInput available, devices=0
[gamepad] config applied: diag=false traceKeys=false provider=nitrome minHold=50ms
[gamepad] native attach(): stage=[object Stage] timer=8ms status=waiting for controller
[gamepad] DEVICE_ADDED [object GameInputDevice]
[gamepad] native device selected: Xbox 360 Controller (XInput STANDARD GAMEPAD) id=XINPUT_DEVICE_0 controls=20
```

短按会被 `KeyInjector` 记日志：

```text
[gamepad] short tap ... holding xxms more
[gamepad] deferred release ...
```

如果看不到 trace 日志，先确认启动的是 debug 版 Flash Player、SWF 编译带 `-debug`、`mm.cfg` 在用户目录且 Flash 进程真正启动。用 `Start-Process` 手工启动探针时引号处理可能不正确；建议用 `subprocess.Popen([exe, swf_path])` 启动验证 SWF。

## 9. 重新编译、打包与更新现有存档包

### 9.1 修改 ActionScript 后必须重编 `Main.swf`

只改 `core/speculum/gamepad/*.as` 不会自动影响已运行的 `Main.swf`。需要：

- 方式 A：在链接缓存工作区重新执行初始化/刷新，`main.py init <url>` 会重新调用 `SWFUtil.build_loader()`，用 mxmlc 以 `-debug`、`-target-player=32.0`、`-swf-version=32`、`-source-path core external` 编译 `out/Main.swf`；
- 方式 B：至少保证重新复制了 `_copy_injection_template()` 后重建 loader；如果只更新 Python 日志/代理代码则无需重编 SWF，但存档包仍需重打。

修改 `core/gamepad.json` 的纯配置不需要重编 SWF；但运行目录 `out/gamepad.json` 每次 `main.py run` 都会被 `write_gamepad_config()` 重写，所以配置应改在模板或打包快照的 `core/gamepad.json`（或修改 `main.py` 的合并逻辑）。

### 9.2 重新打包

```powershell
.\.venv\Scripts\python.exe pack_game.py `
  'D:\WorkSpace\Speculum-4399\runtime_cache\links\<hash>\out' `
  --name '双刃战士（原生手柄版）' `
  --source-url 'https://www.4399.com/flash/14941_2.htm' `
  --exclude 'gamepad.json' --exclude 'gamepad.port'
```

注意：

- `gamepad.json` 是运行时生成的，不应作为游戏静态资源打进 `game/`；
- 包自检会校验 manifest / checksums；
- 打包后更新启动器目录（`speculum.pack_library.PackCatalog().scan(...)` 或启动器刷新按钮）；
- 旧包不会热更新，必须重新选择新包启动。

### 9.3 存档与改键迁移（重要）

Flash 的 `SharedObject`（`.sol`）按 **SWF 的 URL/路径** 分目录。启动器把每个包解到：

```text
runtime_cache\<包SHA256>\run\
```

所以每次重新打包（哈希变化）后，游戏看到的是一个新的 SWF 路径，旧包里的键位、解锁进度等 SharedObject 默认不会自动继承。

双刃战士的存档文件在：

```text
%APPDATA%\Macromedia\Flash Player\#SharedObjects\D2JA2Z8M\
  localhost\WorkSpace\Speculum-4399\runtime_cache\<旧hash>\run\out\Game.swf\so_doubleedged1.sol
```

如果希望玩家保留旧包的改键/进度，新包首次解包（`PackRunner.prepare`）后，把它们复制到新 hash 对应目录：

```text
...\runtime_cache\<新hash>\run\out\Game.swf\so_doubleedged1.sol
```

不要直接改正在运行的旧缓存目录；等新包准备好、游戏进程关闭时复制。当前项目通过这个方式把用户在旧包里保存的 `W,S,A,D,G,H` 改键迁移到了新包。存档中的 `custom_keys` 是 AMF3 数组，前 6 项为玩家 1 的 `[up, down, left, right, attack, jump]`。

## 10. 验证清单

修改手柄相关代码后至少检查：

- [ ] mxmlc 编译成功，`Main.swf` 大小/时间已更新；
- [ ] `main.py run` 或启动器启动后 flashlog 出现 `native GameInput available` 和 `native device selected ... controls=20`；
- [ ] 手柄未被识别时：点击/聚焦游戏窗口、按一下手柄按钮，再观察 `DEVICE_ADDED`；
- [ ] A/B/X/Y、LB/RB、View/Start、L3/R3、左右摇杆与十字键分别测试映射；
- [ ] 快速连按 A（攻击）多次，确认每次都能注入（`diagKeys: true` 时看 `held`/press/release 日志，injected 计数递增）；
- [ ] 斜向推左摇杆，确认能同时得到两个方向键（双刃战士 `cardinalOnlyDiagonals=false`）；
- [ ] 特殊攻击（X）实际发送的是当前“攻击+跳跃”两个键；
- [ ] Y 发送 `space`；
- [ ] 游戏内重新改键后，不重新打包也能在下一 tick 看到 `map`/实际发送键变化；
- [ ] 断连手柄：日志 `DEVICE_REMOVED`，按键释放，重新连接后能恢复；
- [ ] `diag=false` 时不出现覆盖层；打开 `diag=true` 后点击可折叠/展开，内容完整；
- [ ] 重新打包后的新包包含新的 `injection/core/speculum/gamepad/*.as`、`injection/main.py`、`injection/core/gamepad.json`，且不含旧 Python 桥文件；
- [ ] 新包运行缓存中已迁移需要的 `.sol`（若依赖旧改键/进度）。

## 11. 已知限制与后续方向

- 只取第一个可用 `GameInputDevice`；没有多手柄选择 UI。若做双人本地游戏，可选择对应设备或增加设备切换配置。
- 右摇杆（AXIS_2/3）、LT/RT（BUTTON_10/11）当前未映射；如需使用可在 `pumpKeys()` 中接入。
- 游戏如果只认 `Key.isDown` 而不用事件更新表，或者键盘状态由原生扩展/其他方式维护，合成舞台事件可能无效；移植前先检查目标游戏的输入类。
- `NitromeKeyProvider` 依赖游戏全局 `com.nitrome.game.Key.custom` 布局；其他引擎需要新 Provider。
- `GameInput` 是 Flash Player 32 的能力；目标项目已固定使用该版本。若要兼容更旧 Flash Player，需保留独立回退路径，而不是把 socket 桥塞回主流程。
- 窗口处于后台时 Flash Player 可能降低 Timer 频率；应保持游戏窗口前台聚焦。
- 旧 `GamepadInput.as`、`host`/`port`/`portFile` 字段可清理，但清理后要重新编译并重新打包。

## 12. 快速排错

| 现象 | 优先检查 |
|---|---|
| 手柄完全没反应 | flashlog 是否有 `native GameInput available`、`DEVICE_ADDED`、`native device selected`；手柄是否连接；窗口是否聚焦；是否选的是最新包而非旧包 |
| A 键偶尔不触发 | 确认 `minKeyHoldMs` 是否 ≥50；`diagKeys` 看 `held` 是否曾在按下时出现；确认游戏实际 `Key.custom` 的攻击键是否与诊断 `map` 一致；确认游戏 30fps 轮询时 `Key.customDown` 有被调用 |
| 推摇杆有延迟 | 确认 `pollIntervalMs` 为 8；确认 `stickThreshold` 不是过高的旧值；`diag` 中 `LX/LY` 是否随摇杆立刻变化；`cardinalOnlyDiagonals` 是否为 false |
| 斜向只走一个方向 | `core/gamepad.json` 的 `cardinalOnlyDiagonals` 应为 `false`；看 `held` 是否同时有两个方向动作 |
| 改键后仍按旧键 | Provider 是否加载到游戏当前类（`gameKeyProvider=nitrome`、`gameKeyClass` 正确）；游戏内是否真的保存成功；诊断 `map` 显示的实际键码；是否启动的是旧包 |
| 调试框残留/不消失 | `core/gamepad.json` 的 `diag` 是否为 false；运行目录的 `out/gamepad.json` 是否也是 false；是否启动的是重新打包后的 Main.swf |
| 改了代码但游戏没变化 | 只重新打包了存档？必须重新编译 `Main.swf`（`main.py init` 或重建 loader）；是否清除了旧运行缓存/重新选择新包 |

## 13. 关键提交历史（参考）

- `3df521c`：初版通用手柄动态注入 + 按需资源代理（当时还是 Python TCP 桥）
- `2e25318`：降低摇杆阈值、允许斜向、提高轮询/关闭 Nagle
- `d21e218`：逐帧处理 socket 帧、短按 50ms 保持、可折叠诊断
- `937eac0`：**改为纯 ActionScript `flash.ui.GameInput`，删除 Python 桥**（当前采用的方向）

后续修改手柄层时，请以最新提交和本文第 1~12 节的实际代码为准，不要回到已被验证体验很差的 Python/socket 主路径。
