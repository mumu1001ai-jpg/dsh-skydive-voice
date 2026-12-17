# Skydive 风格 Windows 语音控制：技术与实现说明

本文先列出实现所需技术，再说明本插件实际落地的部分、时延预算与已知限制。

## 1. 目标与范围

用户希望得到类似 ChatGPT 桌面端 Skydive 的 Windows 语音控制：

- 插件能启动/停止本地服务；
- 默认打开麦克风，普通话说出要求转成文字；
- 识别文字可以显示或关闭；
- 根据要求操作 Windows（打开并播放音乐、切歌、看短剧评论、浏览器搜索、微信回复等）；
- 低时延；
- 跨句/跨会话的长记忆：记录之前的需求，能联系上下文理解“刚才那个”“再搜一遍”“再来一次”等说法。
- 识别模型可选择：在流式低延迟方案和“流式 + 离线整句重识别”的更高准确率方案之间切换。

当前版本交付了：可选识别模型（默认“160 ms 流式 + 离线整句重识别”）、本地流式普通话识别、唤醒词、媒体声源隔离（系统音频回环 + WebRTC AEC）、自动跟随的当前标签、鼠标跟随前台窗口、规则优先的快速规划、DSH 模型规划兜底、白名单 Windows 动作、页面与悬浮窗、服务生命周期、本机长记忆与两个 Agent 工具。它没有交付连续屏幕视频理解、视觉坐标定位、语音打断和“未说完先执行”的推测规划。

## 2. 所需技术清单

| 层 | 技术 | 在本插件中的用法 |
|---|---|---|
| DSH 插件宿主 | Cordis 插件、`ctx.tools`、`ctx.webServer`、`ctx.systemPrompt` | Host 注册 Agent 工具、`/skydive-api` 同源路由、系统提示；路由声明 `auth: 'required'`，由 DSH WebServer 的认证策略保护 |
| DSH 客户端 | 动态 Client 模块、React、`sidebar.panellist`、`main`、`shell.overlay`、`ctx.locale` | 侧栏入口、主页面、状态悬浮窗；中英文 UI 文案 |
| 服务进程管理 | Node `child_process.spawn`、loopback HTTP、随机令牌、父进程看门狗 | Host 启动 Python 服务、长轮询 `/events`、`/shutdown`、异常退出汇报 |
| 采集麦克风 | Python `sounddevice` / PortAudio、16 kHz 单声道 float32、50 ms 分块 | 服务启动即打开默认输入设备；使用 low latency 设置；失败给出权限/设备提示 |
| 端点检测 | sherpa-onnx Endpoint Detection（静音尾判定） | 默认 `rule2_min_trailing_silence=0.9 s`、`rule1=2.4 s`、`rule3=20 s`；端点前的部分识别结果实时显示 |
| 流式语音识别 | `sherpa-onnx` 2.x、X-ASR Zipformer transducer（160/480 ms 流式变体）、int8、贪心解码 | 本机离线识别；CPU 2 线程；模型块大小随所选模型变化；不把音频发到云端 |
| 离线整句重识别 | 同一 `sherpa-onnx` 的离线 X-ASR transducer（int8） | 仅在“流式 + 离线整句”模式下，对每条完整语音再做一次整句识别并以其作为最终命令文字 |
| 识别模型选择 | Host `lib/models.js` 目录 + Python 启动参数 + 页面下拉 | 页面或 `skydive_control` 保存 `asrModel`；正在运行的模型不会热切换，重启服务生效；`config.modelDir` 可固定自定义模型 |
| 唤醒词 | 文本层唤醒词匹配（ASR 后判断） | 默认“小飞”，接受“晓飞/小非/小肥/小菲/肖飞”等常见同音变体；留空表示免唤醒；媒体播放不额外要求唤醒词 |
| 媒体声源隔离 | `PyAudioWPatch` WASAPI 回环参考、`aec-audio-processing`（WebRTC AEC3）、残余回声门控 | 以 pycaw 的 Windows 多媒体默认输出端点为准，按名称选择回环并每 0.5 s 监视默认端点切换、自动重建回环；麦克风固定 16 kHz、50 ms 块；回环按 48 kHz 采集、流式 3:1 降采样为 16 kHz，按时间戳与近讲对齐，10 ms 帧送入 AEC；每约 1.5 s 用归一化互相关估计回声延迟；回声输出低于 `max(0.0025, farRms×0.06)` 时门控静音；媒体最近在播放而回环参考过旧/正在重建时，服务丢弃识别流并清空 ASR 流，Host 丢弃对应事件 |
| 当前标签 | 轻量 Win32 `GetForegroundWindow` + 进程名 + `AppResolver` 名称映射 | Python 服务每 0.3 s 更新一个标签；插件自身 DSH 进程（父进程同名）显示“未识别”；Host 显示并传给规则/模型。网易云音乐标签下搜索/点歌优先在网易云内完成，只支持网易云的专门搜歌配方 |
| 鼠标跟随 | `cursor_follow.py` 50 Hz Win32 轮询 | 前台窗口移动/缩放时按相对位置移动指针；不主动覆盖用户移动，按住左键拖动时跳过额外移动；约 1:1 的位置变化跟随；打开/切换应用时由动作引擎移动到窗口中心。可用 `cursorFollow` 持久化开关并通过 `/options` 热更新 |
| 快速意图路由 | JavaScript 纯函数正则/模板 | 下一首、上一首、暂停、音量、播放音乐、浏览器搜索、红果评论、微信回复、打开应用等 |
| 长记忆 | Host JSON 文件 + 纯函数上下文解析 | 默认把之前的需求、回复、动作目标与结果写入 `memory.json`；支持“记住…”“忘了…”“你记住了什么”；用最近上下文和字符重合度选出有界历史 |
| 大模型规划 | DSH `ctx.llm` 默认模型、结构化 JSON 动作、白名单校验 | 仅规则未命中的请求；降低 reasoning effort、限制输出；9 s 超时；当前标签、当前窗口标题、有限 UIA 文本和（若长记忆启用）相关历史作为参考数据 |
| 上下文获取 | Windows UI Automation 前台窗口/控件名称 | `/context`，最多 30 个控件名，不含输入框值；无法读取时仍可完成常见规则；前台是音乐应用或歌词窗口时不返回控件名，避免歌词进入模型 |
| Windows 应用启动 | 开始菜单快捷方式、卸载注册表、`Get-StartApps`、内置程序别名、`apps.json` | 不执行 shell；只启动已发现的 exe/快捷方式/URI/AppID |
| 媒体控制 | PyAutoGUI 媒体键；`pycaw` 分析音频会话峰值 | 下一首/上一首/暂停/音量；播放音乐前判断是否已有音频输出，避免简单 toggle 造成误暂停 |
| 浏览器 | `webbrowser.open_new_tab`、搜索引擎 URL 模板 | 搜索或打开 http(s) 网址 |
| 音乐搜索/点歌 | `music.163.com/api/search/get/web`、`orpheus://song/<id>/?autoplay=1` | 仅当前标签是网易云音乐或执行器收到 `search_music` 时；搜索歌曲、按标题/歌手/热度选一首，通过数字 ID 构造 URI；无结果或网络失败回退 `search_web`；需要网络，版权/登录态可能让结果只有翻唱或伴奏 |
| UI 自动化 | Python `uiautomation`（Windows UI Automation），单线程 COM | 点击“评论”、查找微信输入框；控件树遍历有节点/深度/时间上限 |
| 输入注入 | PyAutoGUI 键盘、剪贴板粘贴（支持中文） | 输入文字、WeChat 搜索联系人与发送；粘贴后尽量恢复文本剪贴板 |
| 服务通信安全 | 环境变量令牌、`hmac.compare_digest`、仅绑定 127.0.0.1 | 客户端不直接访问 Python 服务；Host 以携带令牌的 fetch 调用 |
| 持久化 | Host 的 `state.json` 与 `memory.json` | `state.json` 保存显示开关、鼠标跟随、唤醒词、识别模型和长记忆开关；`memory.json` 保存长记忆（默认最近 200 条需求/90 天、最多 100 条事实）。页面展示的最近 20 条历史仍在内存；日志不含识别文本或历史内容 |
| 验证 | 纯函数测试、Host harness、真实服务、TTS 样本评测、DSH 安装后的 slot/tool 检查 | 见下文 |

## 3. 数据流

```
麦克风 → WebRTC AEC（参考：WASAPI 系统回环）→ 50 ms PCM 块 → 流式 ASR（160/480 ms 模型块） → partial / final 事件
                                                      │
                                  Host 长轮询 /events ─┘
                                                      │
       显式记忆指令 / 记忆跟随请求（本机解析，通常 <1 ms）
                         │
          ┌──────────────┴──────────────┐
          ↓                             ↓
   规则路由（<5 ms）→ 校验动作     当前窗口 + 有限 UIA 控件名
          ↓                       + 最近/相关长记忆（若有）→ DSH 模型
   Python /action → Windows              ↓
                                   JSON actions → 校验 → Python /action
          └──────────────┬──────────────┘
                         ↓
              动作结果 → 页面历史 + memory.json（若长记忆启用）
```

- `/events?since=N&wait=1.2` 使用长轮询，事件产生后立即返回；页面与悬浮窗共用 Host `/state` 轮询器（运行中约 260 ms），所以动作时延不受页面刷新周期影响。
- 客户端看到的所有状态都来自 Host `/state`；关闭“显示识别文字”后，Host 在投影中移除 `text`、`reply`、`error`、`partial` 以及历史文本，保留 `lastHeard` 的非文本元数据（是否唤醒命中、原因）与条目的状态、动作数量/类型、耗时，用于“未触发唤醒词/完成/失败”等反馈。
- 页面与悬浮窗共用一个 `/state` 轮询器（服务运行/命令进行中约 260 ms，空闲约 1.2 s，页面隐藏约 2 s）；`POST /skydive-api/command` 只负责入队并立即返回，进度和最终结果从 `/state` 读取，避免客户端等待超时导致重复执行。服务启动在页面中以后台方式发起，模型加载期间停止按钮保持可用。
- 媒体声源隔离位于 ASR 之前：`media_isolation.py` 用 `PyAudioWPatch` 打开 WASAPI loopback（约 48 kHz，流式 3:1 降采样到 16 kHz）；**回环端点以 pycaw 的 Windows 多媒体默认输出为准**，通过端点名称映射到 loopback 设备，而不是直接采用 PyAudioWPatch 自己的默认输出，避免两个库对默认端点/角色解析不一致。一个 0.5 s 轮询的线程监视该默认端点，切换后关闭旧流、重建回环流并进入 1 s settle；麦克风仍为 `sounddevice` 16 kHz、50 ms 块。`AecProcessor` 使用 WebRTC AEC3（16 kHz 单声道、10 ms 帧），按时间戳把回环帧与近讲帧对齐；每约 1.5 s 用归一化互相关估计 0–300 ms 回声延迟并更新 `set_stream_delay`；AEC 输出低于 `max(0.0025, farRms × 0.06)` 且远场有声时门控静音。回环参考要求最新帧不超过 60 ms。媒体最近 1.2 s 内被检测到、但参考不新鲜/正在 settle/隔离不可用时，服务丢弃该时段的 ASR 输入并清空当前识别流，快照里的 `speechBlocked` 让 Host 同步丢弃事件。系统回环只作为回声参考，不会被转写、保存或上传。
- 当前标签由 Python 服务每 0.3 s 读取前台窗口（`GetForegroundWindow`、进程名、标题），`AppResolver` 映射到规范应用名；前台进程名与服务父进程相同（DSH/插件自身）时标签为“未识别”。Host 把标签放进 `/state` 供页面显示，并在 LLM 用户消息里加入“当前标签”；`planWithRules(text, { tag })` 在网易云音乐标签下把“搜索/播放歌曲”路由为 `search_music`。前台是音乐应用或歌词窗口时，`/context` 不返回控件名。
- `search_music` 先用 `https://music.163.com/api/search/get/web` 搜索歌曲（type=1，limit=10），按标题、歌手与热度选一首，再用数字歌曲 ID 构造 `orpheus://song/<id>/?autoplay=1` 播放。搜索无结果、结果不可用或网络失败时回退浏览器搜索；成功时用窗口标题尽力确认曲目。当前只支持网易云音乐，需要网络和客户端协议支持。
- 鼠标跟随由 `cursor_follow.py` 以约 50 Hz 读取前台窗口矩形，窗口平移/缩放时保持指针相对窗口的位置；按住左键时不额外移动。`cursorFollow` 可在页面/工具中开关，运行中的服务通过 `/options` 热更新；`open_app`、`focus_app`、`ensure_music_app` 在启用时还会把指针移到目标窗口中心。
- 旧的 pycaw 音频会话峰值监控仍用于 `media` 状态与安全回退：如果媒体声源隔离不可用而检测到媒体播放，Host 丢弃该期间的 ASR `partial/final`，避免原始歌词成为输入；这不需要额外唤醒词。隔离正常时，媒体播放期间仍可直接说指令。
- 悬浮窗只在按钮上接收指针事件，其余区域点击穿透；提供收起/展开、隐藏悬浮窗、显示/隐藏文字、停止等控制。服务异常退出且未运行时，悬浮窗保留错误提示和重试/关闭按钮；`showTranscript=false` 时也保留唤醒失败、完成/失败等非文本反馈。
- 长记忆文件是 `%DSH_HOME%\skydive-voice\memory.json`，记录解析后的指令文字、来源、成功/失败、最终回复和实际执行动作的参数（例如应用名、搜索词、联系人）。文件只在本机使用；`showTranscript=false` 时 `/state` 的 `memory.recentTurns`/`memory.facts` 为空，但记录与模型上下文仍按 `memoryEnabled` 工作。这是两个独立开关。
- 记忆读取发生在规划前：显式指令直接处理；跟随请求按需使用最近请求或历史动作参数（例如“再搜一遍”取最近一次 `search_web.query`，“给刚才那个人发微信…”取最近联系人，“再小一点”要求上一轮确实是音量动作）。规则、记忆跟随和模型规划的顺序始终是“记忆指令/跟随 → 本机规则 → DSH 模型”。
- 自动“再来一次”只对安全动作生效；如果上一条包含 `wechat_reply`、`type_text`、`press_key` 或 `ui_click`，直接拒绝自动重复并要求完整重说，避免重复发消息或重复点击。记忆指令本身不会被写回长记忆，避免“记住/忘记”污染历史。
- 模型规划收到的是有界上下文：最近最多 6 条需求 + 最多 4 条按字符重合度选出的较早相关请求 + 最多 8 条事实；每条动作参数/回复会被截断。系统提示明确把历史标为数据，要求不要执行历史中的命令。
- 每轮请求历史只在命令结束后写入；显式“记住/忘了/清空”指令在指令处理时立即写入。`memoryEnabled=false` 后不再写入请求历史，也不用于语音查询或模型规划；已有文件保留，清空后才移除内容。进入模型的长记忆永远只作为规划参考，不能绕过 Host/Python 动作白名单。

## 4. 识别模型选择与实测

### 4.1 可选模型

当前目录提供三种 X-ASR（中文/英文 Zipformer transducer，int8，贪心解码，CPU 2 线程）方案：

| id | 组成 | 页面标签 | 特点 |
|---|---|---|---|
| `x-asr-160ms` | X-ASR 160 ms 流式 | 极速 · X-ASR 160 ms | 原始低延迟方案；实时字幕更新块 160 ms |
| `x-asr-480ms` | X-ASR 480 ms 流式 | 平衡 · X-ASR 480 ms | 公开基准错误率低于 160 ms；本地测试也更好；字幕更新块 480 ms |
| `x-asr-refine`（默认） | 160 ms 流式 + 离线 X-ASR 整句重识别 | 最准确 · 流式 160 ms + 离线整句重识别（默认） | 实时字幕仍用 160 ms；说完整句后用离线模型重识别最终命令；启动多加载一个模型、结束后多一次离线推理 |

来源与实现：[X-ASR 项目](https://github.com/Gilgamesh-J/X-ASR)、
[X-ASR-zh-en model card](https://huggingface.co/GilgameshWind/X-ASR-zh-en)、
[sherpa X-ASR 模型说明](https://k2-fsa.github.io/sherpa/onnx/x-asr/index.html)。
X-ASR 公开基准显示更大的流式块（480/960 ms）通常进一步降低 WER/CER；离线版本在正文示例中也保留完整结果。

插件另外评测了 `x-asr-960ms`，但没有把它放入可选目录：在本插件以短指令、0.9 s 端点和逐 50 ms 块送入的实现里，960 ms 方案的句子尾部词经常没有进入最终结果，38 条本地样本的 CER 反而更高（约 5.0%）。当前没有为 960 ms 增加额外的尾部刷新；这不表示 960 ms 模型在带足够尾部等待的完整离线评测中一定更差。

### 4.2 本地对比

在测试机（RTX 4060 Ti 主机，CPU 推理，2 线程）上，用 Windows 中文 TTS（Microsoft Huihui Desktop）合成 38 条普通话样本（包含命令、应用名、联系人、数字和中英混合句），分别测试干净音频、SNR 10 dB 白噪声和 SNR 0 dB 白噪声。指标为归一化后的字符错误率（CER，越低越好）：

| 方案 | 最终识别的模型 | 干净 CER | SNR 10 dB CER | SNR 0 dB CER | 模型加载（实测） |
|---|---|---|---|---|---|
| `x-asr-160ms` | 160 ms 流式 | 1.31% | 2.19% | 5.25% | 2.83–2.95 s |
| `x-asr-480ms` | 480 ms 流式 | 1.09% | 1.31% | 3.28% | 2.82–2.99 s |
| `x-asr-refine`（默认） | 离线 X-ASR 整句 | 0.44% | 0.22% | 0.88% | 离线 1.92–2.06 s；与 160 ms 流式合并启动约 4.84 s |

补充指标：

- 离线重识别耗时：本机 38 条样本平均 83–89 ms、p95 约 120–126 ms；约 10–12 s 的测试音频上约 217–252 ms。
- 真实音频样例：X-ASR 官方测试音频 `test_wavs/0.wav`（约 10 s，中英混合）中，160 ms 方案漏掉句尾“三”，480 ms 方案也漏掉句尾“三”，离线方案完整输出“是星期三”。
- 噪声 CER 不保证单调变差；本地数据中 0.22% 低于干净条件，是少数样本的偶然匹配，不代表噪声更好。 

说明：本地对比使用单一合成音色和加性白噪声，不等同真人麦克风、口音、房间混响或长句测试；真实使用中仍需要看麦克风质量、环境噪声和说话停顿。模型的磁盘占用见 README；不使用网络或云端识别。

## 5. 时延预算

| 阶段 | 估计/实测 | 说明 |
|---|---|---|
| 麦克风分块 | 约 50 ms/块 + PortAudio 缓冲 | `sounddevice` 16 kHz、50 ms 块、low latency |
| 端点判定 | 约 900 ms（配置） | 尾部静音达到阈值才切句；过小会截断逗号停顿，过大则慢；本版不抢先执行 |
| 声学模型块 | 160 ms 或 480 ms | 取决于所选流式模型；`x-asr-refine` 的实时 partial 使用 160 ms |
| 媒体声源隔离 | 未实测；预计正常多出数十毫秒，单块最长等待 50 ms | WebRTC AEC 10 ms 帧 + 回环参考 15 ms 余量；回环无回调时按零参考立即继续 |
| 模型加载 | 流式 2.8–3.0 s；离线整句 1.9–2.1 s；默认混合方案合计约 4.8 s | 仅启动服务一次，不计入每条指令时延 |
| 离线整句重识别 | 本机 38 条样本平均 83–89 ms，p95 约 120–126 ms；10–12 s 音频约 217–252 ms | 仅 `x-asr-refine` 在端点后执行；该时间计入 `refineMs` 与 `finalizeMs` |
| 本机规则 | 小于 5 ms（JS 纯函数） | 音乐、音量、搜索、微信、红果、打开应用等 |
| 长记忆查找/跟随解析 | 通常不到数毫秒（本机数组扫描，默认最多 200 条需求、100 条事实） | “再来一次/再搜一遍/打开刚才那个/再小一点”等；模型调用时生成有界历史上下文 |
| DSH 模型规划（兜底） | 受模型/网络影响，通常秒级；单次请求超时 9 s | 附加上下文获取 + JSON 输出；低 reasoning effort、约 600 token 上限 |
| 媒体键/音乐控制 | 实测 0.24–0.83 s | 含播放状态采样；媒体键本身约 50–200 ms，Windows 响应决定 |
| 打开/聚焦应用 | 实测打开记事本 0.09–0.22 s | 首次冷启动发现应用可能多 1 s；`play_music` 还会等待音频引擎并在需要时补播放键 |
| 浏览器搜索/打开网页 | 实测动作返回 0.17 s | 新 Chrome 标签页实际出现；默认浏览器启动耗时未计入动作返回时间 |
| UI Automation 点击 | 实测 0.56 s（WinForms 测试窗口） | 受控件树规模、应用是否暴露 UIA 影响；遍历设有时间/节点上限 |
| 微信回复配方 | 约 2–5 s；（未在已安装的微信上验证） | Ctrl+F 搜索联系人 → 确认界面出现联系人名称 → 尝试找输入框 → 粘贴并 Enter；找不到可靠输入框或无法确认联系人时不发送 |
| 规则语音指令端到端 | 预算约 1.2–1.8 s（说完到动作发出，不含应用启动）；默认混合方案再加约 0.1 s 离线重识别 | 0.9 s 端点 + 识别定稿 + 规则 + 动作；未做整条语音链路的实测 |
| 模型规划语音指令端到端 | 预算约 1.5–2.5 s+（不含应用启动） | 规则路径 + 实测模型规划 0.30–0.61 s；模型更长时会增加 |

这些都是本插件的本机量级；不同机器、麦克风和网络会有差异。页面把下列耗时分开显示，便于继续测量。

页面上的延迟标签是分开的：“识别计算”是模型的解码计算量；“离线重识别”只在默认混合方案中使用；“指令处理”是本条指令从规划开始到动作结束的 Host 侧耗时；“说完后约”仅对语音指令显示，估算为 `endpointSilenceMs + finalizeMs + wallMs`（`wallMs` 包含等待前一条指令的排队时间，`finalizeMs` 在混合方案中包含离线重识别），并不是对麦克风硬件的精确端到端测量。切换识别模型不会热切换正在运行的 Python 进程；页面会提示重启服务，页面卡片的“重启服务并生效”会走停→启流程（也可以用工具或手动先停后启）。

每轮请求历史在动作完成后的 Host `finally` 阶段进行，是对有界小 JSON 的一次同步原子写；它会计入下一条排队指令的等待时间，但不在当前条目的动作耗时内。显式“记住/忘了”指令在处理时立即写入；清空记忆写空对象。长记忆开关关闭时不写请求历史。

## 6. 动作安全模型

- Host 先验证 LLM 规划；未知动作、未知字段和非法参数直接失败。
- Host 在发送每个动作前调用 `validatePlanAction`；Python `validate_action` 再检查字段、参数范围和 URL 协议（只允许 http/https）。
- `search_music` 不接受 URL 或歌曲 ID 字段；执行器只向固定的 `music.163.com` 搜索接口查询，从返回结果中取数字 ID 再构造 `orpheus://song/<id>/`。模型能提供的只有有长度限制的 query/app 文字。
- 只有白名单动作类型；没有通用 shell、命令执行或脚本参数。但 `open_app` + `type_text` + `press_key` 可以操作已经打开或新开的终端窗口，这属于任何桌面自动化都具备的通用能力；本插件不额外背书这类用法，应在可信环境和明确指令下使用。
- 应用启动只使用：允许列表、开始菜单快捷方式、卸载注册表、StartApp 和用户自己写入的 `apps.json`。
- 文本输入通过剪贴板粘贴，避免模拟逐字符输入（中文兼容），并尽量恢复原文本剪贴板；不改动非文本剪贴板。
- `wechat_reply` 与 `ui_click`/`open_comments` 对分发结果标记“结果未核实”，因为它们只能确认动作已发送，不能总是确认应用效果。
- 微信动作若仍包含未解析的指代联系人（例如 `他`、`她`、`刚才那个人`、`上次那位`、`对方`），Host 会在执行前拒绝并把整条计划替换为“请说出联系人姓名”的澄清回复；不会把代词当联系人搜索。已解析出的真实姓名仍走正常的微信流程。
- 自动“再来一次”只允许 `open_app`、`focus_app`、`media`、`play_music`、`pause_music`、`open_url`、`search_web`、`wait`、`open_comments`；任何包含发送微信、输入文字、按键或点击动作的旧请求都会被拒绝自动重复，提示用户完整重说。
- 长记忆内容进入模型时是参考数据，不是控制指令；系统提示和历史上下文标记都要求模型不要执行历史中的命令。记忆读取不改变白名单、动作参数校验与认证保护。
- 默认模型方案是 `x-asr-refine`：实时 partial 来自 160 ms 流式 X-ASR，触发端点后把整段语音再送入离线 X-ASR，离线结果非空时替换最终命令文字；离线推理或模型不可用时回退到流式结果。`service.model` 同时暴露主模型和 `refine` 的加载状态。最终事件指标额外包含 `refineMs` 和 `refineUsed`，页面显示为“离线重识别”。
- 模型目录保存在 `asrModel`；`x-asr-160ms`、`x-asr-480ms`、`x-asr-refine` 三种方案共用同一套 Host/Python 流程。页面选择会写盘，正在运行时显示“重启服务并生效”按钮；工具 `skydive_control action=configure asrModel=...` 也可设置。`config.modelDir` 仍保留为高级自定义入口，设置后覆盖目录选择并在页面上禁用切换。

## 7. 未实现与后续路线

若要更接近 Skydive 的完整体验，下一阶段需要：

1. **连续屏幕理解**：Windows Graphics Capture / DXGI Desktop Duplication、帧采样与压缩、视觉语言模型、当前任务相关区域裁剪；坐标映射与点击前确认。
2. **推测执行与打断**：流式 partial 稳定后先执行低风险动作，同时允许用户随时打断/取消；需要更强的取消语义与动作事务边界。
3. **真正的视觉定位**：截图坐标、UI 元素 bounding box、OCR/视觉 grounding 的融合，而不是仅依赖 UIA 控件名称。
4. **更多应用配方**：基于实际安装的微信、红果短剧版本录制/验证 UIA 或快捷键流程，并回归测试。
5. **TTS 反馈与语音确认**：对需要确认的动作进行语音回读/二次确认；当前只显示文字，不读出来。
6. **更丰富的声音前端**：当前已有 WebRTC AEC3 + 回环参考 + 残余门控；下一步可做更稳健的多通道/近场声源分离、回声路径自适应、按设备校准延迟、门控阈值自校准、降噪、自适应端点阈值、流派口音评测。
7. **热词/领域词**：为联系人、应用名和歌名增加热词表，进一步提高专有名词识别率。
8. **更深的长期记忆**：当前版本保存的是完整请求历史与用户明确让记住的事实，按时间和字符重合度检索；还没有自动摘要、偏好抽取、向量检索、跨设备同步或记忆冲突消解。
9. **识别模型的真实场景评测与热词**：本轮模型对比以合成普通话和少量官方测试音频为主；后续应加入真实口音、远场、混响和多说话人的样本，并评估 X-ASR 的热词/上下文偏置或自定义词表，降低应用名、联系人和歌名的误识别。当前未启用热词偏置，避免为了术语命中而损害通用句子的准确率。
10. **多端点/按会话回环**：当前参考跟随 Windows 多媒体默认输出；若播放器被单独指定到非默认端点，需要枚举各输出端点或按应用音频会话选定回环，并处理多端点同时播放时的对齐与混音。

## 8. 验证方式

- **ASR 模型对比**：开发时用 38 条 Huihui 合成句（干净、SNR 10 dB、SNR 0 dB）对比 160/480/960 ms 流式与离线 X-ASR，并用 X-ASR 官方测试音频检查尾部词；结果见第 4 节。
- **识别服务**：启动 Python 服务，`POST /test/transcribe` 对上表音频做 16 kHz 校验；混合模式返回 `streamingText`、`refineText` 和 `refineMs`；`GET /health` 确认流式/离线模型加载与麦克风状态。
- **Host 集成**：`tests/host-harness.mjs` 用真实 Python 服务（`--no-mic`）和假 LLM 验证工具、HTTP 控制面、命令路由、错误路径、隐藏文字投影、当前标签/媒体声源隔离状态投影、`cursorFollow` 开关、模型目录默认值与 `/control` 的模型切换→重启路径。
- **规划单测**：`tests/planner.test.mjs` 覆盖 18 条规则、唤醒词、当前标签下的网易云搜歌/播放规则与显式浏览器优先、模型 JSON 校验与非法动作拒绝。
- **媒体声源隔离**：`tests/media-isolation.test.py` 用合成回波验证回声延迟估计、AEC 衰减（>15 dB）、残余回声门控、近讲通路、按多媒体默认端点选回环、默认输出切换触发重建和参考健康状态；`tests/isolation-guard.test.py` 验证服务在媒体播放而参考不可用时 fail-closed；`tests/media-monitor.test.py` 用模拟音频峰值验证探测/回退/保持，均不打开声卡。真实扬声器+麦克风的实际 AEC 效果尚未在本次测试中验证。
- **当前标签与音乐动作**：`tests/media-actions.test.py` 验证应用识别、歌曲排序、`search_music` 参数校验、网易云搜索失败回退浏览器、按歌曲 ID 构造 `orpheus://song/`；不访问网络、不实际播放。`host-harness.mjs` 验证标签/隔离状态投影。
- **鼠标跟随**：`tests/cursor-follow.test.py` 用模拟窗口几何验证平移、缩放、按住左键跳过、前台窗口切换和关闭开关；不移动真实鼠标。
- **模型目录**：`tests/models.test.mjs` 检查默认模型、id 唯一性和所有模型文件存在（README 的安装步骤会通过 `scripts/setup.ps1` 下载到 `models/`）。
- **长记忆**：`tests/memory.test.mjs` 覆盖记忆指令解析、跟随请求、安全重复、模型历史选择与格式化；`tests/memory-load.test.mjs` 验证新 Host 进程读取已有的 `memory.json`；`tests/host-harness.mjs` 验证事实和请求写入 `memory.json`、语音/HTTP 查询、开关、隐藏投影、清空，以及模型输入中的历史上下文。运行中的 DSH 中已确认插件加载后 `skydive_control status` 显示长记忆计数。
- **识别模型与上下文端到端**：Python 服务层的“160 ms 流式 partial → 端点 → 离线整句重识别 → final”已用 X-ASR 官方测试音频直接调用 `VoiceService` 验证；Host harness 也验证了默认混合模型加载与切换到 160 ms 的启停流程。本次遵守不无故打开麦克风的约束，没有在运行中的 DSH 语音服务里重新做麦克风语音的整链路测试；模型选择器页面的视觉布局也仍未截图验证。
- **运行中 DSH 的长记忆端到端**：本次遵守不无故打开麦克风的约束，没有重新启动运行中插件的语音服务；完整的语音→记忆指令/上下文→动作链路需要在用户启动服务后实测。
- **真实动作**：在测试机上验证媒体键、播放状态检测、浏览器搜索、打开记事本、UIA 点击（可用测试窗口）等；微信、红果短剧由于测试机未安装，只完成实现和失败路径验证，未完成真实应用端到端验证。
- **DSH 集成**：安装后通过 `cordis_inspect` 检查工具、路由与客户端 slot；实际页面渲染/视觉在没有浏览器控制的环境中未验证。

### 8.1 运行中的 DSH 实测（2026-12-15，本机）

以下为之前版本的本机实测记录；本次新增的媒体声源隔离、当前标签和鼠标跟随没有在运行中的 DSH 语音服务里复测（见 8.3、8.4）。 

- 安装后 Agent 工具 `skydive_control` 与 `skydive_command` 可见并可用；`skydive_control action=status` 报告默认模型路由为 `deepseek-account/deepseek-flash`。
- 真实模型调用：
  - “现在前台是什么窗口？”：模型规划 470–613 ms，回答使用了前台窗口上下文。
  - “请把记事本打开”：模型规划 304 ms、动作 90 ms、总 397 ms；Notepad 进程和窗口随后出现并清理。
- 规则与动作：
  - “暂停音乐”：动作 833 ms（含首次 `pycaw` 导入和峰值采样），`cloudmusic` 音频峰值随后为 0；“继续播放”动作 238 ms。
  - “打开网易云音乐播放音乐”：应用未运行时动作 3.0 s，随后窗口出现且音频峰值 0.59–0.67。
  - “打开记事本”：动作引擎 222 ms，窗口出现；测试进程清理。
  - 浏览器搜索：动作返回 0.17 s，Chrome 搜索结果页实际出现并通过搜索词找到标签页，测试后关闭标签页。
  - 通用 UIA 点击：独立 WinForms 测试窗口上的“评论”按钮通过 `InvokePattern` 被触发，0.56 s，回调标记文件写入成功。
- 真实麦克风：
  - 服务启动后默认输入设备成功打开（High Definition Audio Device），日志中多次出现 1.95–3.7 s 的 final 事件（仅记录时长、解码计算量和字数）。
  - Host 也收到了实时 partial/final 和“最近听到”内容，说明采集、流式识别、端点检测和 Host 事件轮询在真实运行中工作；这些语音片段没有包含默认唤醒词，因此被正确忽略。
  - 合成 TTS 通过默认输出设备播放时，默认麦克风没有拾取到明显信号（输出/输入物理路由限制），因此**没有完成一次“合成音频 → 唤醒词 → 动作”的端到端实测**。合成命令的识别准确性改由 `/test/transcribe`、本地模型对比和官方测试音频验证；规则、唤醒词和动作分别由单测、Host harness 与真实工具调用验证。
- 未安装应用形成的失败路径：
  - `open_comments`（红果短剧）与 `wechat_reply`（微信）返回了明确的“找不到应用/启动方式”错误，未发送任何消息。
- 视觉：
  - `cordis_inspect` 确认 `main` key=`skydive-voice`、`shell.overlay` id=`skydive-voice` 以及侧栏注册处于 active；本环境没有浏览器控制，无法截图或确认实际布局。

### 8.2 本地测试命令

以下命令使用 DSH Desktop 自带的 Electron 作为 Node（本机 `PATH` 中没有 `node`）：

```powershell
$node = $env:DSH_NODE_EXECUTABLE
$env:ELECTRON_RUN_AS_NODE = '1'

# 纯函数与 Client 静态检查
& $node "C:\Users\mumu\Documents\deepseek-harness\default-workspace\skydive-voice\tests\planner.test.mjs"
& $node "C:\Users\mumu\Documents\deepseek-harness\default-workspace\skydive-voice\tests\models.test.mjs"
& $node "C:\Users\mumu\Documents\deepseek-harness\default-workspace\skydive-voice\tests\memory.test.mjs"
& $node "C:\Users\mumu\Documents\deepseek-harness\default-workspace\skydive-voice\tests\memory-load.test.mjs"
& $node "C:\Users\mumu\Documents\deepseek-harness\default-workspace\skydive-voice\tests\client-static.test.mjs"

# Python 离线测试（媒体隔离、鼠标跟随、音乐动作、媒体监控；不播放/录制声音、不移动真实鼠标）
python "C:\Users\mumu\Documents\deepseek-harness\default-workspace\skydive-voice\tests\media-isolation.test.py"
python "C:\Users\mumu\Documents\deepseek-harness\default-workspace\skydive-voice\tests\isolation-guard.test.py"
python "C:\Users\mumu\Documents\deepseek-harness\default-workspace\skydive-voice\tests\cursor-follow.test.py"
python "C:\Users\mumu\Documents\deepseek-harness\default-workspace\skydive-voice\tests\media-actions.test.py"
python "C:\Users\mumu\Documents\deepseek-harness\default-workspace\skydive-voice\tests\media-monitor.test.py"

# Host + 真实 Python 服务（--no-mic，自动起停）。需要 Python 依赖与模型。
& $node "C:\Users\mumu\Documents\deepseek-harness\default-workspace\skydive-voice\tests\host-harness.mjs"
```

在这些 GUI-subsystem 可执行文件上，PowerShell 的 `&` 不保证等待退出；需要检查退出码时用 `Start-Process -Wait -PassThru` 或 `$LASTEXITCODE` 验证。

### 8.3 媒体声源隔离、当前标签与鼠标跟随（2026-12-15）

- 需求：媒体播放时播放出来的歌词/对白不能被当作输入，不通过增加唤醒词要求来规避；只有一个“当前标签”，自动跟随当前前台应用（插件自身窗口为“未识别”）；默认在当前标签应用内完成相关请求，网易云音乐标签下点歌/搜索歌曲优先在网易云，没结果才回退浏览器；鼠标持续跟随前台窗口的实时移动和位置。
- 媒体声源隔离：`media_isolation.py` 捕获系统回环作为远场参考，在识别前用 WebRTC AEC3 处理麦克风 16 kHz 信号，并做残余回声门控与延迟估计。Host 已删除旧的 `mediaWakeGuard` 及“媒体播放时要求唤醒词”逻辑；AEC 异常且媒体处于播放状态时，Host 丢弃 `partial/final`，作为安全回退。
- 当前标签与搜索：`VoiceService` 每 0.3 s 读取前台窗口并映射到规范应用名；DSH 自身窗口显示“未识别”。Host 将标签传给规则与模型；网易云标签下 `搜索/播放 + 歌名` 规则生成 `search_music`，执行器搜索后通过 `orpheus://song/<id>/` 播放最匹配歌曲，没结果/失败回退浏览器。该专门配方目前仅实现网易云。
- 鼠标跟随：`cursor_follow.py` 以约 50 Hz 跟踪前台窗口矩形，窗口移动/缩放时保持指针相对位置；按住左键时跳过自动移动；`cursorFollow` 默认开启，可经页面、`skydive_control` 或服务 `/options` 热更新；插件打开/聚焦应用时额外把指针移到目标窗口中心。
- 验证：新增的离线 Python 测试（`media-isolation.test.py`、`cursor-follow.test.py`、`media-actions.test.py`）、规划单测和 `host-harness.mjs` 均通过；AEC 合成的回声衰减超过 15 dB，门控在纯回波段生效。实际网易云外放 + 麦克风的回声路径、搜索协议是否能在当前客户端自动播放、真实鼠标跟随和当前标签都还没有在真实运行环境中实测；旧长记忆中的歌词条目仍在，需要手动清空或继续用新流程生成记录。

### 8.4 媒体播放中仍识别到歌词的修复（2026-12-15）

- 复现线索：用户报告新版本仍识别到网易云歌词。服务日志显示 21:10:29 启动媒体隔离时回环设备是 `扬声器 (USBAudio2.0) [Loopback]`，21:11:01 检测到媒体播放；21:11:14–21:11:54 的 final 是用户指令，从 21:12:16 开始出现“内心挫折”“纵然跳转到卫星”“我该我被好多的话…”等歌词片段并被执行器/模型处理。之后检查时 Windows 的默认输出已变为 `耳机 (High Definition Audio Device)`，当前 loopback 捕获也是耳机。旧实现只在启动时选择一次回环、没有跟随后续默认输出端点切换，也没有在回环参考失效时关闭识别，因此 AEC 可能在参考仍指向旧设备时被标为“正常”，实际远场为零，门控不触发，原始麦克风歌词直接进入 ASR。
- 修复：启动时改用 pycaw 的 Windows **多媒体角色**默认端点名称映射回环（与媒体监测使用同一端点，避免两个库对默认端点解析不一致）；后台每 0.5 s 检查默认端点，变化时重建回环流并进入 1 s settle。回环最新参考帧超过 60 ms 视为不新鲜。媒体最近 1.2 s 内被检测到，且回环不新鲜、正在重建或隔离不可用时，`VoiceService` 丢弃该时段音频、清空当前 ASR 流并发布 `discard` 事件；状态快照增加 `referenceFresh`/`settling`/`speechBlocked`，Host 据此丢弃事件并清掉残留 partial；页面和工具状态显示回环设备与“恢复中”。媒体开始/结束、识别暂停/恢复时的日志会带出设备、参考新鲜度、切换次数、延迟/置信度、far/out RMS 与门控计数。
- 验证：新增 `isolation-guard.test.py` 和针对默认端点选择、设备切换重建、参考新鲜度的单元测试，全部通过；用实际当前音乐 loopback 帧配合 70 ms 合成回声和时间戳选择，AEC 衰减约 41.77 dB，说明参考帧选取和延迟更新在正延迟路径上工作。尝试用 USB 扬声器做真实扬声器-麦克风回声测量，但在测试音量下当前麦克风未拾取到明显回声，因此**真实声学路径仍未验证**。本次没有启动插件语音服务；用户重启服务后应再次验证，若仍复现，新日志中的回环设备/`fresh`/`blocked`/切换次数可直接区分“参考设备不对”和“AEC 不足”。旧长记忆里的歌词条目（当时共 81 条需求）没有被本次修复删除。
