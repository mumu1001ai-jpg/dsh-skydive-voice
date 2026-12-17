window.__ModuleLoader__.load({
  id: 'dsh-skydive-voice',
  factory(require) {
    const React = require('react')
    const h = React.createElement
    const { useEffect, useRef, useState, useSyncExternalStore } = React

    const NS = 'skydive'
    const API = '/skydive-api'
    const WAKE_MAX = 20
    const COMMAND_MAX = 500

    const TEXTS = {
      zh: {
        nav: '语音控电脑',
        title: 'Skydive 语音控电脑',
        subtitle: '用普通话说出要求：本机识别普通话，再按规则或 DSH 模型操作 Windows。',
        loading: '正在连接插件…',
        loadFailed: '暂时读不到插件状态：{error}',
        connectionLost: '和插件服务的连接暂时中断，正在重试。',
        'footer.privacy': '普通话识别在本机进行，不保存录音；媒体声源隔离使用本机系统音频回环与回声消除，不采集或上传播放内容。开启长记忆时，需求、回复和动作目标会保存在本机，相关历史也可能随模型请求发给 DSH 模型。',
        'footer.actions': '动作按指令立即执行，只使用受限制的 Windows 动作清单。',
        'phase.stopped': '未启动',
        'phase.starting': '正在启动',
        'phase.stopping': '正在停止',
        'phase.loading_model': '正在加载识别模型',
        'phase.opening_mic': '正在打开麦克风',
        'phase.listening': '正在聆听',
        'phase.idle': '已启动（麦克风关闭）',
        'phase.mic_error': '麦克风不可用',
        'phase.error': '出错',
        'phase.unknown': '状态未知',
        'service.title': '语音服务',
        'service.hint': '启动后会打开默认麦克风并持续本地识别，直到停止服务。',
        'service.start': '启动服务',
        'service.stop': '停止服务',
        'service.starting': '正在启动…',
        'service.stopping': '正在停止…',
        'service.retryMic': '重试麦克风',
        'service.mic': '麦克风',
        'service.micUnknown': '尚未打开',
        'service.micDisabled': '测试模式（未启用）',
        'service.micOk': '可用 · {name}',
        'service.micUnavailable': '不可用',
        'service.model': '识别模型',
        'service.llm': '模型规划',
        'service.llmReady': '未匹配规则的请求由 DSH 模型规划（{label}）',
        'service.llmUnavailable': '当前没有可用的 DSH 默认模型，仅使用本机快捷规则。',
        'service.mediaIsolation': '媒体声源隔离',
        'service.mediaIsolationOk': '开启（{engine}，回环：{device}，延迟约 {delay} ms）',
        'service.mediaIsolationOff': '未启用（测试模式）',
        'service.mediaIsolationPending': '服务未运行',
        'service.mediaIsolationError': '异常：{error}',
        'service.mediaIsolationRecovering': '开启（{engine}，回环：{device}，参考音频恢复中）',
        'service.isolationWarning': '媒体声源隔离未就绪；播放媒体时语音输入会被暂停，以免歌词被当成指令。请检查启动日志和音频输出设备。',
        'service.isolationReferenceWarning': '回环参考音频中断或输出设备已切换，播放媒体时语音输入会暂停；服务正在自动重新跟随默认输出设备。',
        'service.errorTitle': '服务错误',
        'tag.label': '当前标签：{name}',
        'tag.unknown': '未识别',
        'tag.programTitle': '程序标签',
        'tag.programLabel': '程序标签：{name}',
        'tag.programLocked': '已锁定 · {name}',
        'tag.programLockedTarget': '已锁定 · {name}（对象：{target}）',
        'tag.programUnlocked': '未锁定（跟随前台：{foreground}）',
        'tag.programHint': '后续指令默认在当前程序标签内执行，除非说“打开浏览器”“打开网易云”等切换程序才更新。',
        'tag.clear': '清除标签',
        'tag.presetWechat': '微信',
        'tag.presetNetease': '网易云音乐',
        'tag.presetBrowser': '浏览器',
        'display.title': '显示与唤醒',
        'display.showTranscript': '显示识别文字',
        'display.showTranscriptHint': '关闭后，页面、悬浮窗和历史不显示识别文字、输入指令和回复；状态与操作数量仍保留。这里只控制显示，长记忆由下方“长记忆”开关控制。',
        'display.overlay': '显示悬浮窗',
        'display.overlayHint': '服务运行时在右下角显示状态和实时识别。',
        'display.cursorFollow': '鼠标跟随窗口',
        'display.cursorFollowHint': '插件运行时，前台窗口移动或缩放时鼠标指针会保持相对位置跟随。按住左键拖动窗口时不会额外拉动鼠标。',
        'display.wakeWord': '唤醒词',
        'display.wakeWordHint': '说指令前先说唤醒词；留空则直接执行。外放音乐或嘈杂环境不建议留空。',
        'display.wakeWordPlaceholder': '小飞（留空表示不需要）',
        'display.save': '保存唤醒词',
        'display.saving': '正在保存…',
        'asr.title': '识别模型',
        'asr.select': '选择识别模型',
        'asr.hint': '切换会保存设置；正在运行时需要重启服务才会加载新模型。',
        'asr.current': '当前生效：{model}',
        'asr.none': '服务未运行；启动后使用所选模型。',
        'asr.pending': '已选择 {model}；重启服务后生效。',
        'asr.restart': '重启服务并生效',
        'asr.restarting': '正在重启…',
        'asr.unavailable': '未安装 / 未导入',
        'asr.custom': 'config.modelDir 固定了识别模型：{name}',
        'asr.customHint': '移除 modelDir 配置后，可在这里从内置模型或本地导入的大模型中选择。',
        'asr.model.fast': '极速 · X-ASR 160 ms',
        'asr.model.fastHint': '最低延迟，适合短指令；实时字幕约每 160 ms 更新。',
        'asr.model.balanced': '平衡 · X-ASR 480 ms',
        'asr.model.balancedHint': '官方基准错误率低于 160 ms，实时字幕约每 480 ms 更新。',
        'asr.model.refine': '最准确（纯 CPU）· 流式 160 ms + 离线整句重识别（默认）',
        'asr.model.refineHint': '实时字幕用 160 ms 模型，说完后用离线 X-ASR 重识别整句；最终结果更准，本机测试中离线重识别约 0.1 s。',
        'asr.model.qwen3_1_7b': '增强大模型 · Qwen3-ASR-1.7B（INT8 / Q8 量化）',
        'asr.model.qwen3_1_7bHint': '160 ms 实时预览 + 本地 GPU 整句重识别（max_new_tokens=128）；复杂场景错误率较 480 ms 降约 35%，支持 22 种中文方言与中英混说。',
        'asr.model.qwen3_0_6b': '轻量大模型 · Qwen3-ASR-0.6B（FP16 / Q8）',
        'asr.model.qwen3_0_6bHint': '160 ms 实时预览 + 本地 GPU 整句重识别（max_new_tokens=128）；速度最快、显存极省，支持 22 种中文方言与中英混说。',
        'asr.model.glm_nano': '桌面短句大模型 · GLM-ASR-Nano-2512（Audio FP16 + LLM Q8_0）',
        'asr.model.glm_nanoHint': '160 ms 实时预览 + 本地 GPU 整句重识别（max_new_tokens=128）；针对桌面轻声/耳语、键盘噪音与粤语口音专项优化。',
        'asr.specTitle': '模型能力与显存预估（切换前参考）',
        'asr.specGain': '能力提升',
        'asr.specLatency': '预计延迟',
        'asr.specAccuracy': '参考正确率',
        'asr.specSize': '模型大小',
        'asr.specVram': '显存占用',
        'asr.specMaxTokens': '短句上限',
        'asr.specMaxTokensValue': 'max_new_tokens = {tokens}（桌面短句限制，防止尾音幻觉并压缩 KV 显存）',
        'asr.optionalTitle': '可选高精度语音大模型（支持本地路径导入）',
        'asr.optionalHint': '先查看下方能力提升、延迟、正确率、体积与显存占用，再导入本地模型目录（默认支持 D:\\voicellm）并选用。',
        'asr.importRootLabel': '一键扫描导入本地模型目录',
        'asr.importRootPlaceholder': '例如：D:\\voicellm',
        'asr.importScan': '扫描并导入',
        'asr.importing': '正在导入…',
        'asr.importOne': '导入路径',
        'asr.importPathPlaceholder': '输入模型目录或 .gguf 路径，例如 D:\\voicellm\\...',
        'asr.imported': '已导入 · {detail}',
        'asr.notImported': '未导入',
        'asr.useModel': '选用此模型',
        'asr.usingModel': '已选中',
        'asr.importOk': '已导入 {count} 个本地模型。',
        'asr.importNone': '该目录中暂未扫描到可用的 GGUF+mmproj 或 Transformers 模型文件。',
        'asr.previewLabel': '查看参数',
        'command.title': '直接输入',
        'command.placeholder': '输入一句普通话指令，例如：打开网易云音乐播放音乐',
        'command.send': '执行',
        'command.sending': '执行中…',
        'command.needService': '先启动语音服务并等它准备就绪，才能执行输入的指令。',
        'command.hint': '输入的指令与本机规则、模型规划和 Windows 执行走同一套流程。',
        'heard.title': '识别文字',
        'heard.partial': '正在识别…',
        'heard.latest': '最近识别',
        'heard.empty': '还没有听到语音。',
        'heard.hidden': '识别文字已隐藏。',
        'heard.wakeMiss': '没有包含唤醒词「{wake}」',
        'heard.wakeOnly': '只听到唤醒词「{wake}」',
        'heard.tooLong': '指令太长，已忽略。',
        'heard.hint': '说「{wake}」后说出要求，例如：打开网易云音乐播放音乐',
        'heard.hintNoWake': '直接说出要求，例如：打开网易云音乐播放音乐（外放音乐或嘈杂环境建议设置唤醒词）',
        'history.title': '指令历史',
        'history.empty': '还没有指令。',
        'history.hidden': '识别文字已关闭，历史内容已隐藏；下面只保留操作数量和状态。',
        'history.hiddenCount': '执行了 {count} 个操作',
        'history.hiddenNoAction': '没有执行桌面操作',
        'history.voice': '语音',
        'history.typed': '输入',
        'history.queued': '排队中',
        'history.planning': '理解中',
        'history.executing': '执行中',
        'history.done': '完成',
        'history.failed': '失败',
        'history.actionSuccess': '成功',
        'history.actionFailed': '失败',
        'history.planRule': '本机规则',
        'history.planLlm': 'DSH 模型',
        'history.planMemory': '长记忆',
        'history.memoryUsed': '已用长记忆',
        'history.actionUnverified': '结果未核实',
        'history.reply': '回复',
        'history.error': '错误',
        'history.actions': '动作',
        'history.durationAsr': '识别计算 {ms} ms',
        'history.durationRefine': '离线重识别 {ms} ms',
        'history.durationRule': '规则 {ms} ms',
        'history.durationLlm': '模型 {ms} ms',
        'history.durationActions': '动作 {ms} ms',
        'history.durationEndpoint': '端点等待 {ms} ms',
        'history.durationTotal': '指令处理 {ms} ms',
        'history.durationAfterSpeech': '说完后约 {ms} ms',
        'overlay.hearing': '正在识别…',
        'overlay.thinking': '正在理解…',
        'overlay.executing': '正在执行…',
        'overlay.done': '已完成',
        'overlay.failed': '未完成',
        'overlay.stop': '停止',
        'overlay.stopAria': '停止语音服务',
        'overlay.collapse': '收起',
        'overlay.expand': '展开',
        'overlay.hide': '隐藏',
        'overlay.hideAria': '隐藏悬浮窗',
        'overlay.hideText': '隐藏文字',
        'overlay.showText': '显示文字',
        'overlay.retry': '重试',
        'overlay.dismiss': '关闭',
        'overlay.wake': '唤醒词：{wake}',
        'overlay.noWake': '直接监听',
        'overlay.hidden': '识别文字已隐藏',
        'overlay.error': '语音服务异常',
        'memory.title': '长记忆',
        'memory.enable': '启用长记忆',
        'memory.enableHint': '记录之前的需求，用于理解“刚才那个”“再搜一遍”“再来一次”等上下文。关闭后不再记录，也不再用于规划；已有记忆仍保留，可清空。',
        'memory.voiceHint': '也可以说“记住我喜欢用网易云音乐”“再搜一遍”“给刚才那个人发微信说……”。',
        'memory.summary': '已保存 {turns} 条需求、{facts} 条记住的信息',
        'memory.empty': '还没有长记忆。',
        'memory.hidden': '识别文字已关闭，记忆内容隐藏；仍可清空。',
        'memory.factsTitle': '记住的信息',
        'memory.turnsTitle': '最近需求',
        'memory.clear': '清空记忆',
        'memory.clearConfirm': '再点一次确认清空',
        'memory.busy': '正在清空…',
        'memory.disabledHint': '长记忆已关闭；已有记录不会被使用，也不会记录新需求，清空后不可恢复。',
      },
      en: {
        nav: 'Voice control',
        title: 'Skydive voice control',
        subtitle: 'Speak a Mandarin request; local speech recognition and either fast local rules or a DSH model operate Windows.',
        loading: 'Connecting to the plugin…',
        loadFailed: 'Could not read plugin state yet: {error}',
        connectionLost: 'The connection to the plugin service was interrupted. Retrying.',
        'footer.privacy': 'Mandarin recognition runs locally and no audio is saved; media isolation uses local system-audio loopback and echo cancellation without capturing or uploading playback content. With long-term memory on, requests, replies, and action targets are stored locally, and related history may be sent to the DSH model with a request.',
        'footer.actions': 'Actions run immediately from the request and use only the restricted Windows action list.',
        'phase.stopped': 'Stopped',
        'phase.starting': 'Starting',
        'phase.stopping': 'Stopping',
        'phase.loading_model': 'Loading speech model',
        'phase.opening_mic': 'Opening microphone',
        'phase.listening': 'Listening',
        'phase.idle': 'Running (microphone off)',
        'phase.mic_error': 'Microphone unavailable',
        'phase.error': 'Error',
        'phase.unknown': 'Unknown state',
        'service.title': 'Voice service',
        'service.hint': 'Starting opens the default microphone and keeps recognizing locally until you stop the service.',
        'service.start': 'Start service',
        'service.stop': 'Stop service',
        'service.starting': 'Starting…',
        'service.stopping': 'Stopping…',
        'service.retryMic': 'Retry microphone',
        'service.mic': 'Microphone',
        'service.micUnknown': 'Not opened yet',
        'service.micDisabled': 'Test mode (off)',
        'service.micOk': 'Available · {name}',
        'service.micUnavailable': 'Unavailable',
        'service.model': 'Speech model',
        'service.llm': 'Model planner',
        'service.llmReady': 'Requests that miss rules are planned by the DSH model ({label})',
        'service.llmUnavailable': 'No DSH default model is available; only local rules will run.',
        'service.mediaIsolation': 'Media source isolation',
        'service.mediaIsolationOk': 'On ({engine}, loopback: {device}, delay ~{delay} ms)',
        'service.mediaIsolationOff': 'Off (test mode)',
        'service.mediaIsolationPending': 'Service not running',
        'service.mediaIsolationError': 'Error: {error}',
        'service.mediaIsolationRecovering': 'On ({engine}, loopback: {device}, reference audio recovering)',
        'service.isolationWarning': 'Media source isolation is not ready; voice input is paused while media plays so lyrics cannot become commands. Check the startup log and audio output device.',
        'service.isolationReferenceWarning': 'The loopback reference is interrupted or the output device changed; voice input is paused while media plays. The service is automatically following the new default output device.',
        'service.errorTitle': 'Service error',
        'tag.label': 'Current tag: {name}',
        'tag.unknown': 'Unidentified',
        'tag.programTitle': 'Program tag',
        'tag.programLabel': 'Program tag: {name}',
        'tag.programLocked': 'Locked · {name}',
        'tag.programLockedTarget': 'Locked · {name} (target: {target})',
        'tag.programUnlocked': 'Unlocked (foreground: {foreground})',
        'tag.programHint': 'Follow-up requests stay inside the locked program and only switch when you explicitly open another app.',
        'tag.clear': 'Clear tag',
        'tag.presetWechat': 'WeChat',
        'tag.presetNetease': 'NetEase Music',
        'tag.presetBrowser': 'Browser',
        'display.title': 'Display and wake phrase',
        'display.showTranscript': 'Show recognized text',
        'display.showTranscriptHint': 'When off, recognized speech, typed requests, and replies are hidden in the page, overlay, and history; status and action counts remain. This only controls display; long-term memory has its own switch below.',
        'display.overlay': 'Show floating overlay',
        'display.overlayHint': 'Show status and live recognition in the corner while the service runs.',
        'display.cursorFollow': 'Cursor follows window',
        'display.cursorFollowHint': 'While the service runs, the mouse pointer keeps its relative position as the foreground window moves or resizes. Dragging with the left button held does not add extra movement.',
        'display.wakeWord': 'Wake phrase',
        'display.wakeWordHint': 'Say this phrase before a spoken request. Leave it empty to run requests without one. Not recommended with speakers or background noise.',
        'display.wakeWordPlaceholder': 'e.g. 小飞 (empty = no wake phrase)',
        'display.save': 'Save wake phrase',
        'display.saving': 'Saving…',
        'asr.title': 'Recognition model',
        'asr.select': 'Choose recognition model',
        'asr.hint': 'Changing the model saves the choice; a running service must be restarted to load it.',
        'asr.current': 'Active: {model}',
        'asr.none': 'Service is not running; the selected model will be used at startup.',
        'asr.pending': 'Selected {model}; restart the service to apply.',
        'asr.restart': 'Restart service to apply',
        'asr.restarting': 'Restarting…',
        'asr.unavailable': 'not installed / not imported',
        'asr.custom': 'config.modelDir fixes the recognition model: {name}',
        'asr.customHint': 'Remove the modelDir config to choose a built-in or imported model here.',
        'asr.model.fast': 'Fast · X-ASR 160 ms',
        'asr.model.fastHint': 'Lowest latency for short commands; live captions update about every 160 ms.',
        'asr.model.balanced': 'Balanced · X-ASR 480 ms',
        'asr.model.balancedHint': 'Lower error rate than 160 ms in X-ASR benchmarks; live captions update about every 480 ms.',
        'asr.model.refine': 'Most accurate (CPU) · 160 ms streaming + offline refine (default)',
        'asr.model.refineHint': 'Uses the 160 ms model for live captions, then re-decodes the complete utterance with the offline X-ASR model; more accurate final text, with about 0.1 s of extra offline inference in our local test.',
        'asr.model.qwen3_1_7b': 'LLM ASR · Qwen3-ASR-1.7B (INT8 / Q8)',
        'asr.model.qwen3_1_7bHint': '160 ms live captions + local GPU utterance recognition (max_new_tokens=128); ~35% lower complex CER than X-ASR 480 ms, 22 Chinese dialects + 30 languages.',
        'asr.model.qwen3_0_6b': 'Light LLM ASR · Qwen3-ASR-0.6B (FP16 / Q8)',
        'asr.model.qwen3_0_6bHint': '160 ms live captions + local GPU utterance recognition (max_new_tokens=128); lowest GPU latency and VRAM footprint with 22 dialects.',
        'asr.model.glm_nano': 'Desktop LLM ASR · GLM-ASR-Nano-2512 (Audio FP16 + LLM Q8_0)',
        'asr.model.glm_nanoHint': '160 ms live captions + local GPU utterance recognition (max_new_tokens=128); tuned for desktop whispers, keyboard noise, and Cantonese.',
        'asr.specTitle': 'Model capability & VRAM preview (before switching)',
        'asr.specGain': 'Accuracy gain',
        'asr.specLatency': 'Est. latency',
        'asr.specAccuracy': 'Benchmark accuracy',
        'asr.specSize': 'Disk size',
        'asr.specVram': 'VRAM usage',
        'asr.specMaxTokens': 'Short-sentence cap',
        'asr.specMaxTokensValue': 'max_new_tokens = {tokens} (bounded for short desktop commands to save KV VRAM and prevent hallucinations)',
        'asr.optionalTitle': 'Optional GPU LLM-ASR models (local path import)',
        'asr.optionalHint': 'Review expected gain, latency, accuracy, model size, and VRAM below before importing a local folder (e.g. D:\\voicellm).',
        'asr.importRootLabel': 'Scan & import local model root folder',
        'asr.importRootPlaceholder': 'e.g. D:\\voicellm',
        'asr.importScan': 'Scan & import',
        'asr.importing': 'Importing…',
        'asr.importOne': 'Import path',
        'asr.importPathPlaceholder': 'Enter model directory or .gguf path, e.g. D:\\voicellm\\...',
        'asr.imported': 'Imported · {detail}',
        'asr.notImported': 'Not imported',
        'asr.useModel': 'Use model',
        'asr.usingModel': 'Selected',
        'asr.importOk': 'Imported {count} local model(s).',
        'asr.importNone': 'No valid GGUF+mmproj or Transformers model files were found in that directory.',
        'asr.previewLabel': 'Inspect specs',
        'command.title': 'Type a request',
        'command.placeholder': 'Type a Mandarin request, for example: 打开网易云音乐播放音乐',
        'command.send': 'Run',
        'command.sending': 'Running…',
        'command.needService': 'Start the voice service and wait until it is ready before running typed requests.',
        'command.hint': 'Typed requests use the same rules, model planner, and Windows executor as voice commands.',
        'heard.title': 'Recognized text',
        'heard.partial': 'Recognizing…',
        'heard.latest': 'Last heard',
        'heard.empty': 'No speech heard yet.',
        'heard.hidden': 'Recognized text is hidden.',
        'heard.wakeMiss': 'Did not include the wake phrase “{wake}”',
        'heard.wakeOnly': 'Only heard the wake phrase “{wake}”',
        'heard.tooLong': 'The request was too long and was ignored.',
        'heard.hint': 'Say “{wake}” then a request, for example 打开网易云音乐播放音乐',
        'heard.hintNoWake': 'Say a request directly, for example 打开网易云音乐播放音乐 (set a wake phrase in noisy rooms or with speakers)',
        'history.title': 'Request history',
        'history.empty': 'No requests yet.',
        'history.hidden': 'Recognized text is off. History content is hidden and only action counts and status remain.',
        'history.hiddenCount': 'Ran {count} action(s)',
        'history.hiddenNoAction': 'No desktop actions were run',
        'history.voice': 'Voice',
        'history.typed': 'Typed',
        'history.queued': 'Queued',
        'history.planning': 'Planning',
        'history.executing': 'Executing',
        'history.done': 'Done',
        'history.failed': 'Failed',
        'history.actionSuccess': 'Success',
        'history.actionFailed': 'Failed',
        'history.planRule': 'Local rule',
        'history.planLlm': 'DSH model',
        'history.planMemory': 'Memory',
        'history.memoryUsed': 'Used memory',
        'history.actionUnverified': 'Unverified',
        'history.reply': 'Reply',
        'history.error': 'Error',
        'history.actions': 'Actions',
        'history.durationAsr': 'ASR compute {ms} ms',
        'history.durationRefine': 'Offline refine {ms} ms',
        'history.durationRule': 'Rule {ms} ms',
        'history.durationLlm': 'Model {ms} ms',
        'history.durationActions': 'Actions {ms} ms',
        'history.durationEndpoint': 'Endpoint wait {ms} ms',
        'history.durationTotal': 'Request handling {ms} ms',
        'history.durationAfterSpeech': 'After speech ≈ {ms} ms',
        'overlay.hearing': 'Recognizing…',
        'overlay.thinking': 'Planning…',
        'overlay.executing': 'Executing…',
        'overlay.done': 'Done',
        'overlay.failed': 'Failed',
        'overlay.stop': 'Stop',
        'overlay.stopAria': 'Stop the voice service',
        'overlay.collapse': 'Collapse',
        'overlay.expand': 'Expand',
        'overlay.hide': 'Hide',
        'overlay.hideAria': 'Hide floating overlay',
        'overlay.hideText': 'Hide text',
        'overlay.showText': 'Show text',
        'overlay.retry': 'Retry',
        'overlay.dismiss': 'Dismiss',
        'overlay.wake': 'Wake phrase: {wake}',
        'overlay.noWake': 'Listening without wake phrase',
        'overlay.hidden': 'Recognized text hidden',
        'overlay.error': 'Voice service error',
        'memory.title': 'Long-term memory',
        'memory.enable': 'Enable long-term memory',
        'memory.enableHint': 'Records prior requests so follow-ups like “that one”, “search again”, or “do that again” have context. When off, nothing new is recorded or used for planning; existing memories remain until cleared.',
        'memory.voiceHint': 'You can also say “记住我喜欢用网易云音乐”, “再搜一遍”, or “给刚才那个人发微信说……”.',
        'memory.summary': '{turns} requests and {facts} saved facts',
        'memory.empty': 'No long-term memories yet.',
        'memory.hidden': 'Recognized text is off, so memory content is hidden; you can still clear it.',
        'memory.factsTitle': 'Saved facts',
        'memory.turnsTitle': 'Recent requests',
        'memory.clear': 'Clear memory',
        'memory.clearConfirm': 'Click again to clear',
        'memory.busy': 'Clearing…',
        'memory.disabledHint': 'Long-term memory is off; existing records are not used and new requests are not recorded. Clearing cannot be undone.',
      },
    }

    const PHASE_KEYS = new Set([
      'stopped', 'starting', 'stopping', 'loading_model', 'opening_mic', 'listening',
      'idle', 'mic_error', 'error',
    ])
    const STATUS_KEYS = new Set(['queued', 'planning', 'executing', 'done', 'failed'])
    const ASR_MODEL_TEXTS = {
      'x-asr-160ms': { label: 'asr.model.fast', hint: 'asr.model.fastHint' },
      'x-asr-480ms': { label: 'asr.model.balanced', hint: 'asr.model.balancedHint' },
      'x-asr-refine': { label: 'asr.model.refine', hint: 'asr.model.refineHint' },
      'qwen3-asr-1.7b-q8': { label: 'asr.model.qwen3_1_7b', hint: 'asr.model.qwen3_1_7bHint' },
      'qwen3-asr-0.6b': { label: 'asr.model.qwen3_0_6b', hint: 'asr.model.qwen3_0_6bHint' },
      'glm-asr-nano-2512-q8': { label: 'asr.model.glm_nano', hint: 'asr.model.glm_nanoHint' },
    }

    function interpolate(template, params) {
      return String(template).replace(/\{(\w+)\}/g, (_, key) => (
        params && params[key] !== undefined && params[key] !== null ? String(params[key]) : `{${key}}`
      ))
    }

    function makeTranslator(translate, t) {
      const primary = typeof translate === 'function' ? translate : (typeof t === 'function' ? t : null)
      return (key, params) => {
        if (primary) {
          try {
            const value = primary(key, params)
            if (typeof value === 'string' && value !== key) return value
          } catch {
            // Fall through to the Chinese dictionary; the UI must stay usable.
          }
        }
        return interpolate(TEXTS.zh[key] ?? key, params)
      }
    }

    function errorMessage(error) {
      if (error && typeof error.message === 'string') return error.message
      return String(error ?? '')
    }

    async function postJson(path, body, timeoutMs) {
      const response = await fetch(`${API}${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json; charset=utf-8' },
        body: JSON.stringify(body ?? {}),
        cache: 'no-store',
        signal: AbortSignal.timeout(timeoutMs ?? 30000),
      })
      const data = await response.json().catch(() => ({}))
      if (!response.ok || !data || data.ok === false) {
        throw new Error((data && data.error) || `HTTP ${response.status}`)
      }
      return data
    }

    /**
     * One shared /state poller feeds both the page and the HUD.  Polling is
     * faster while the service runs or a command is in flight, and pauses when
     * no mounted component needs it.  The page/HUD stay responsive without
     * two independent request loops racing each other.
     */
    function createStateStore() {
      let snapshot = { state: null, error: '' }
      const listeners = new Set()
      let timer = 0
      let generation = 0
      let active = false

      function emit(next) {
        snapshot = next
        for (const listener of Array.from(listeners)) listener()
      }

      function delay() {
        if (typeof document !== 'undefined' && document.hidden) return 2000
        const state = snapshot.state
        if (state && state.service && state.service.running) return 260
        if (state && state.activeId) return 260
        return 1200
      }

      function schedule(waitMs) {
        if (!active) return
        clearTimeout(timer)
        timer = setTimeout(poll, waitMs === undefined ? delay() : waitMs)
      }

      async function poll() {
        if (!active) return
        const epoch = generation
        let next = null
        try {
          const response = await fetch(`${API}/state`, {
            cache: 'no-store',
            signal: AbortSignal.timeout(6000),
          })
          const data = await response.json().catch(() => ({}))
          if (!response.ok || !data || data.ok === false) {
            throw new Error((data && data.error) || `HTTP ${response.status}`)
          }
          next = { state: data, error: '' }
        } catch (error) {
          next = { state: snapshot.state, error: errorMessage(error) }
        }
        if (active && epoch === generation) emit(next)
        if (active && epoch === generation) schedule()
      }

      function subscribe(listener) {
        listeners.add(listener)
        if (!active) {
          active = true
          generation += 1
          schedule(0)
        }
        return () => {
          listeners.delete(listener)
          if (!listeners.size) {
            active = false
            generation += 1
            clearTimeout(timer)
            timer = 0
          }
        }
      }

      function setState(state) {
        generation += 1
        emit({ state, error: '' })
        schedule()
      }

      return {
        subscribe,
        getSnapshot: () => snapshot,
        setState,
      }
    }

    const stateStore = createStateStore()

    function usePluginState() {
      const snapshot = useSyncExternalStore(stateStore.subscribe, stateStore.getSnapshot, stateStore.getSnapshot)
      return { state: snapshot.state, pollError: snapshot.error, setState: stateStore.setState }
    }

    function phaseKey(phase) {
      return PHASE_KEYS.has(phase) ? phase : 'unknown'
    }

    function phaseTone(phase) {
      if (phase === 'listening') return 'ok'
      if (['starting', 'loading_model', 'opening_mic', 'stopping'].includes(phase)) return 'warn'
      if (['mic_error', 'error'].includes(phase)) return 'error'
      return 'idle'
    }

    function statusTone(status) {
      if (status === 'done') return 'ok'
      if (status === 'failed') return 'error'
      if (status === 'queued' || status === 'planning' || status === 'executing') return 'warn'
      return 'idle'
    }

    function formatTime(ts) {
      try {
        return new Date(ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
      } catch {
        return ''
      }
    }

    function formatMs(value) {
      return Number.isFinite(value) ? String(Math.round(value)) : '--'
    }

    function phaseLabel(tr, phase) {
      return tr(`phase.${phaseKey(phase)}`)
    }

    function statusLabel(tr, status) {
      return tr(`history.${STATUS_KEYS.has(status) ? status : 'queued'}`)
    }

    function planSourceLabelKey(source) {
      if (source === 'llm') return 'history.planLlm'
      if (source === 'memory') return 'history.planMemory'
      return 'history.planRule'
    }

    const PAGE_CSS = `
      .skydive-page {
        height: 100%; min-height: 0; box-sizing: border-box; overflow: auto;
        display: flex; flex-direction: column; gap: 16px;
        padding: 20px clamp(16px, 3vw, 32px) 28px;
        color: var(--dsw-alias-label-primary); font-size: 13px; line-height: 1.55;
      }
      .skydive-header { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; flex-wrap: wrap; }
      .skydive-header-status { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; justify-content: flex-end; }
      .skydive-tag-chip { max-width: min(360px, 72vw); overflow: hidden; text-overflow: ellipsis; }
      .skydive-tag-bar {
        margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--dsw-alias-border-l1);
        display: flex; flex-direction: column; gap: 6px;
      }
      .skydive-tag-actions { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
      .skydive-title { margin: 0; font-size: 24px; line-height: 1.25; font-weight: 650; letter-spacing: -0.01em; }
      .skydive-subtitle { margin: 6px 0 0; max-width: 68ch; color: var(--dsw-alias-label-secondary); }
      .skydive-grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.12fr); gap: 14px; align-items: start; }
      @media (max-width: 900px) { .skydive-grid { grid-template-columns: minmax(0, 1fr); } }
      .skydive-col { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
      .skydive-card {
        box-sizing: border-box; min-width: 0; padding: 16px; border-radius: 14px;
        border: 1px solid var(--dsw-alias-border-l1); background: var(--dsw-alias-bg-layer-1);
      }
      .skydive-card-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 12px; }
      .skydive-card-title { margin: 0; font-size: 14px; line-height: 1.3; font-weight: 650; }
      .skydive-chip {
        display: inline-flex; align-items: center; gap: 6px; flex: 0 0 auto; max-width: 100%;
        padding: 3px 10px; border-radius: 999px; white-space: nowrap;
        border: 1px solid var(--dsw-alias-border-l2); background: var(--dsw-alias-bg-layer-2);
        color: var(--dsw-alias-label-primary); font-size: 12px; line-height: 1.5;
      }
      .skydive-chip-sm { padding: 1px 8px; font-size: 11px; }
      .skydive-chip .skydive-dot { margin-top: 0; }
      .skydive-dot {
        width: 8px; height: 8px; margin-top: 6px; flex: 0 0 auto; border-radius: 50%;
        background: var(--dsw-alias-state-idle-primary);
      }
      .skydive-dot[data-tone="ok"] { background: var(--dsw-alias-state-success-primary); }
      .skydive-dot[data-tone="warn"] { background: var(--dsw-alias-state-warn-primary); }
      .skydive-dot[data-tone="error"] { background: var(--dsw-alias-state-error-primary); }
      .skydive-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
      .skydive-between { justify-content: space-between; }
      .skydive-muted { color: var(--dsw-alias-label-secondary); }
      .skydive-small { font-size: 12px; }
      .skydive-btn {
        appearance: none; display: inline-flex; align-items: center; justify-content: center; gap: 6px;
        box-sizing: border-box; min-height: 34px; padding: 7px 13px; border-radius: 9px; cursor: pointer;
        border: 1px solid var(--dsw-alias-border-l2); background: transparent; color: var(--dsw-alias-label-primary);
        font: inherit; line-height: 1.2;
      }
      .skydive-btn:hover:not(:disabled) { background: var(--dsw-alias-bg-layer-2); }
      .skydive-btn:focus-visible { outline: 2px solid var(--dsw-alias-brand-primary); outline-offset: 2px; }
      .skydive-btn:disabled { opacity: 0.5; cursor: default; }
      .skydive-btn-primary {
        border-color: var(--dsw-alias-brand-primary); background: var(--dsw-alias-brand-primary);
        color: var(--dsw-alias-bg-base); font-weight: 600;
      }
      .skydive-btn-primary:hover:not(:disabled) { background: var(--dsw-alias-brand-primary); filter: brightness(1.06); }
      .skydive-btn-block { width: 100%; }
      .skydive-kv { display: grid; grid-template-columns: 82px minmax(0, 1fr); gap: 8px 12px; margin: 0; }
      .skydive-kv dt { color: var(--dsw-alias-label-secondary); }
      .skydive-kv dd { margin: 0; min-width: 0; overflow-wrap: anywhere; }
      .skydive-input {
        box-sizing: border-box; width: 100%; min-height: 34px; padding: 7px 10px; border-radius: 9px;
        border: 1px solid var(--dsw-alias-border-l2); background: transparent; color: inherit; font: inherit;
      }
      .skydive-input::placeholder { color: var(--dsw-alias-label-secondary); opacity: 0.85; }
      .skydive-input:focus { outline: 2px solid var(--dsw-alias-brand-primary); outline-offset: 1px; }
      .skydive-input:disabled { opacity: 0.55; }
      .skydive-inline-form { display: flex; gap: 8px; align-items: center; margin-top: 8px; }
      .skydive-inline-form .skydive-input { flex: 1 1 auto; min-width: 0; }
      .skydive-settings-row { display: flex; align-items: center; justify-content: space-between; gap: 14px; padding: 9px 0; }
      .skydive-settings-row + .skydive-settings-row { border-top: 1px solid var(--dsw-alias-border-l1); }
      .skydive-settings-label { font-weight: 550; }
      .skydive-settings-hint { margin-top: 2px; color: var(--dsw-alias-label-secondary); font-size: 12px; }
      .skydive-wake { padding-top: 12px; border-top: 1px solid var(--dsw-alias-border-l1); }
      .skydive-toggle {
        flex: 0 0 auto; appearance: none; width: 42px; height: 24px; padding: 2px; margin: 2px 0 0;
        border-radius: 999px; border: 1px solid var(--dsw-alias-border-l2);
        background: var(--dsw-alias-bg-layer-2); cursor: pointer; display: inline-flex; align-items: center;
        transition: background 0.15s;
      }
      .skydive-toggle[aria-checked="true"] { background: var(--dsw-alias-brand-primary); border-color: var(--dsw-alias-brand-primary); }
      .skydive-toggle:focus-visible { outline: 2px solid var(--dsw-alias-brand-primary); outline-offset: 2px; }
      .skydive-toggle:disabled { opacity: 0.5; cursor: default; }
      .skydive-toggle-knob {
        width: 18px; height: 18px; border-radius: 50%; background: var(--dsw-alias-bg-base);
        transition: transform 0.15s; transform: translateX(0);
      }
      .skydive-toggle[aria-checked="true"] .skydive-toggle-knob { transform: translateX(18px); }
      .skydive-notice {
        box-sizing: border-box; padding: 9px 11px; border-radius: 10px; margin: 0;
        border: 1px solid var(--dsw-alias-border-l2); background: var(--dsw-alias-bg-layer-2);
        color: var(--dsw-alias-label-primary); white-space: pre-wrap; overflow-wrap: anywhere; font-size: 12px;
      }
      .skydive-error { border-color: var(--dsw-alias-state-error-primary); color: var(--dsw-alias-state-error-primary); }
      .skydive-error { max-height: 220px; overflow: auto; }
      .skydive-error-title { margin: 0 0 4px; font-weight: 650; }
      .skydive-heard-box {
        min-height: 54px; padding: 10px 12px; border-radius: 10px;
        border: 1px solid var(--dsw-alias-border-l1); background: var(--dsw-alias-bg-layer-2);
      }
      .skydive-heard-label { margin-bottom: 2px; color: var(--dsw-alias-label-secondary); font-size: 12px; }
      .skydive-transcript { font-size: 16px; line-height: 1.45; font-weight: 600; overflow-wrap: anywhere; }
      .skydive-transcript-partial { color: var(--dsw-alias-brand-primary); }
      .skydive-inline-note { margin-top: 4px; color: var(--dsw-alias-state-warn-primary); font-size: 12px; }
      .skydive-hint { margin: 8px 0 0; color: var(--dsw-alias-label-secondary); font-size: 12px; }
      .skydive-entry {
        padding: 11px 12px; border-radius: 11px; border: 1px solid var(--dsw-alias-border-l1);
        background: var(--dsw-alias-bg-layer-2);
      }
      .skydive-entry + .skydive-entry { margin-top: 9px; }
      .skydive-entry-head { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
      .skydive-entry-time { margin-left: auto; color: var(--dsw-alias-label-secondary); font-size: 12px; font-variant-numeric: tabular-nums; }
      .skydive-entry-text { margin-top: 8px; font-weight: 600; overflow-wrap: anywhere; }
      .skydive-memory-summary { margin: 8px 0 0; color: var(--dsw-alias-label-secondary); font-size: 12px; }
      .skydive-memory-heading {
        margin: 12px 0 0; color: var(--dsw-alias-label-secondary); font-size: 12px; font-weight: 650;
      }
      .skydive-memory-list {
        list-style: none; margin: 6px 0 0; padding: 0; display: flex; flex-direction: column; gap: 5px;
      }
      .skydive-memory-item { display: flex; align-items: flex-start; gap: 8px; min-width: 0; font-size: 12px; }
      .skydive-memory-time {
        flex: 0 0 auto; color: var(--dsw-alias-label-secondary); font-variant-numeric: tabular-nums;
      }
      .skydive-memory-state { flex: 0 0 auto; color: var(--dsw-alias-label-secondary); }
      .skydive-memory-text { min-width: 0; overflow-wrap: anywhere; }
      .skydive-actions { list-style: none; margin: 8px 0 0; padding: 0; display: flex; flex-direction: column; gap: 5px; }
      .skydive-action-row { display: flex; align-items: flex-start; gap: 7px; min-width: 0; }
      .skydive-action-mark { flex: 0 0 auto; width: 14px; text-align: center; font-weight: 700; }
      .skydive-action-mark[data-ok="true"] { color: var(--dsw-alias-state-success-primary); }
      .skydive-action-mark[data-ok="false"] { color: var(--dsw-alias-state-error-primary); }
      .skydive-action-main { min-width: 0; flex: 1 1 auto; overflow-wrap: anywhere; }
      .skydive-action-meta { color: var(--dsw-alias-label-secondary); font-size: 12px; white-space: nowrap; }
      .skydive-action-error { margin-top: 2px; color: var(--dsw-alias-state-error-primary); font-size: 12px; }
      .skydive-action-unverified { margin-left: 6px; color: var(--dsw-alias-state-warn-primary); font-size: 12px; }
      .skydive-reply { margin-top: 8px; color: var(--dsw-alias-label-primary); overflow-wrap: anywhere; }
      .skydive-reply-label { margin-right: 6px; color: var(--dsw-alias-label-secondary); font-size: 12px; }
      .skydive-entry-error { margin-top: 7px; color: var(--dsw-alias-state-error-primary); font-size: 12px; overflow-wrap: anywhere; }
      .skydive-metrics { display: flex; flex-wrap: wrap; gap: 4px 11px; margin-top: 8px; color: var(--dsw-alias-label-secondary); font-size: 12px; font-variant-numeric: tabular-nums; }
      .skydive-spec-box {
        margin-top: 10px; padding: 10px 12px; border-radius: 10px;
        border: 1px solid var(--dsw-alias-border-l1); background: var(--dsw-alias-bg-layer-2);
        font-size: 12px;
      }
      .skydive-spec-title { font-weight: 650; margin: 0 0 6px; color: var(--dsw-alias-label-primary); }
      .skydive-spec-kv { display: grid; grid-template-columns: 74px minmax(0, 1fr); gap: 4px 10px; margin: 0; }
      .skydive-spec-kv dt { color: var(--dsw-alias-label-secondary); }
      .skydive-spec-kv dd { margin: 0; min-width: 0; overflow-wrap: anywhere; }
      .skydive-import-section {
        margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--dsw-alias-border-l1);
        display: flex; flex-direction: column; gap: 10px;
      }
      .skydive-llm-card {
        padding: 10px 12px; border-radius: 10px;
        border: 1px solid var(--dsw-alias-border-l1); background: var(--dsw-alias-bg-layer-2);
        display: flex; flex-direction: column; gap: 6px; font-size: 12px;
      }
      .skydive-llm-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
      .skydive-llm-name { font-weight: 650; font-size: 13px; color: var(--dsw-alias-label-primary); }
      .skydive-btn-sm { min-height: 28px; padding: 4px 10px; font-size: 12px; border-radius: 8px; }
      .skydive-footer { color: var(--dsw-alias-label-secondary); font-size: 12px; }
      .skydive-footer p { margin: 0; }
      .skydive-footer p + p { margin-top: 3px; }
      .skydive-sr-only {
        position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px;
        overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0;
      }
      @media (prefers-reduced-motion: reduce) {
        .skydive-toggle, .skydive-toggle-knob { transition: none; }
      }
    `

    const HUD_CSS = `
      .skydive-hud {
        position: fixed; right: 24px; bottom: 24px; z-index: 20; pointer-events: none;
        box-sizing: border-box; width: min(320px, calc(100vw - 32px));
        padding: 10px 12px; border-radius: 14px;
        border: 1px solid var(--dsw-alias-border-l2); background: var(--dsw-alias-bg-overlay);
        color: var(--dsw-alias-label-primary); font-size: 12px; line-height: 1.45;
        display: flex; flex-direction: column; gap: 8px;
      }
      .skydive-hud-mini {
        width: auto; max-width: min(260px, calc(100vw - 32px));
        padding: 8px 10px; flex-direction: row; align-items: center; gap: 8px;
      }
      .skydive-hud-top { display: flex; align-items: flex-start; gap: 9px; min-width: 0; }
      .skydive-hud-mini .skydive-hud-top { flex: 1 1 auto; align-items: center; gap: 7px; }
      .skydive-hud-dot {
        width: 9px; height: 9px; margin-top: 5px; flex: 0 0 auto; border-radius: 50%;
        background: var(--dsw-alias-state-idle-primary);
      }
      .skydive-hud-mini .skydive-hud-dot { margin-top: 0; }
      .skydive-hud-dot[data-tone="ok"] { background: var(--dsw-alias-state-success-primary); }
      .skydive-hud-dot[data-tone="warn"] { background: var(--dsw-alias-state-warn-primary); }
      .skydive-hud-dot[data-tone="error"] { background: var(--dsw-alias-state-error-primary); }
      .skydive-hud-main { min-width: 0; flex: 1 1 auto; }
      .skydive-hud-text {
        font-size: 13px; font-weight: 600; overflow-wrap: anywhere;
        display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
      }
      .skydive-hud-meta {
        margin-top: 3px; color: var(--dsw-alias-label-secondary); font-size: 12px; overflow-wrap: anywhere;
        display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
      }
      .skydive-hud-mini .skydive-hud-text { font-size: 12px; display: block; }
      .skydive-hud-mini .skydive-hud-meta { margin-top: 0; display: block; white-space: nowrap; }
      .skydive-hud-actions { display: flex; flex-wrap: wrap; gap: 6px; pointer-events: none; }
      .skydive-hud-btn {
        flex: 0 0 auto; appearance: none; pointer-events: auto; padding: 3px 8px; min-height: 26px;
        border-radius: 8px; cursor: pointer; font-size: 12px;
        border: 1px solid var(--dsw-alias-border-l2); background: transparent; color: var(--dsw-alias-label-primary); font-family: inherit;
      }
      .skydive-hud-btn:hover:not(:disabled) { background: var(--dsw-alias-bg-layer-2); }
      .skydive-hud-btn:focus-visible { outline: 2px solid var(--dsw-alias-brand-primary); outline-offset: 2px; }
      .skydive-hud-btn:disabled { opacity: 0.5; cursor: default; }
      .skydive-hud-error {
        margin-top: 4px; color: var(--dsw-alias-state-error-primary); font-size: 12px; overflow-wrap: anywhere;
        display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
      }
      @media (prefers-reduced-motion: reduce) { .skydive-hud, .skydive-hud-btn { transition: none; } }
    `

    function StatusDot({ tone, className = 'skydive-dot' }) {
      return h('span', { className, 'data-tone': tone, 'aria-hidden': true })
    }

    function StatusChip({ tone, label, small = false }) {
      return h('span', { className: `skydive-chip${small ? ' skydive-chip-sm' : ''}` },
        h(StatusDot, { tone }),
        label)
    }

    function NavIcon({ size = 20, active = false }) {
      return h('svg', {
        width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor',
        strokeWidth: 1.7, strokeLinecap: 'round', strokeLinejoin: 'round',
        style: { display: 'block', color: active ? 'var(--dsw-alias-brand-primary)' : 'currentColor' },
        'aria-hidden': true, focusable: false,
      },
      h('rect', { x: 8.2, y: 2.8, width: 7.6, height: 11.2, rx: 3.8 }),
      h('path', { d: 'M5.2 11.6a6.8 6.8 0 0 0 13.6 0' }),
      h('path', { d: 'M12 18.4v2.9' }),
      h('path', { d: 'M8.7 21.3h6.6' }),
      h('path', { d: 'M17.8 6.2l2.2-2.2M18.3 10.2l2.6-.4', opacity: 0.55 }))
    }

    function Switch({ label, checked, disabled, onChange }) {
      return h('button', {
        type: 'button', role: 'switch', 'aria-label': label, 'aria-checked': checked,
        className: 'skydive-toggle', disabled, onClick: onChange,
      }, h('span', { className: 'skydive-toggle-knob' }))
    }

    function Page({ translate, t }) {
      const tr = makeTranslator(translate, t)
      const { state, pollError, setState } = usePluginState()
      const [serviceBusy, setServiceBusy] = useState('')
      const [savingKey, setSavingKey] = useState('')
      const [serviceError, setServiceError] = useState('')
      const [settingsError, setSettingsError] = useState('')
      const [memoryError, setMemoryError] = useState('')
      const [clearArmed, setClearArmed] = useState(false)
      const [asrSaving, setAsrSaving] = useState(false)
      const [asrError, setAsrError] = useState('')
      const [asrNotice, setAsrNotice] = useState('')
      const [previewModelId, setPreviewModelId] = useState('')
      const [importRootDraft, setImportRootDraft] = useState('')
      const [importRootDirty, setImportRootDirty] = useState(false)
      const [pathDrafts, setPathDrafts] = useState({})
      const [importingKey, setImportingKey] = useState('')
      const [commandError, setCommandError] = useState('')
      const [wakeDraft, setWakeDraft] = useState('')
      const [wakeDirty, setWakeDirty] = useState(false)
      const [commandText, setCommandText] = useState('')
      const [sending, setSending] = useState(false)
      const mounted = useRef(true)

      const service = state ? state.service : null
      const settings = state ? state.settings : null
      const phase = service ? service.phase : 'stopped'
      const running = Boolean(service && service.running)
      const ready = Boolean(service && service.ready)
      const showText = Boolean(settings && settings.showTranscript)
      const wakeWord = settings ? settings.wakeWord : ''
      const currentWake = settings ? settings.wakeWord : null
      const lastHeard = state ? state.lastHeard : null
      const activeEntry = state && state.activeId
        ? (state.history || []).find(entry => entry.id === state.activeId)
        : null
      const latestEntry = state && state.history && state.history.length ? state.history[0] : null
      const shownEntry = activeEntry || latestEntry
      const statusAnnouncement = state
        ? `${phaseLabel(tr, phase)}${shownEntry ? ` · ${statusLabel(tr, shownEntry.status)}` : ''}`
        : ''
      let finalAnnouncement = ''
      if (state) {
        if (showText && lastHeard && lastHeard.text) {
          finalAnnouncement = lastHeard.text
        } else if (!showText && lastHeard) {
          if (lastHeard.reason === 'wake-miss') finalAnnouncement = tr('heard.wakeMiss', { wake: wakeWord })
          else if (lastHeard.reason === 'wake-only') finalAnnouncement = tr('heard.wakeOnly', { wake: wakeWord })
          else if (lastHeard.reason === 'too-long') finalAnnouncement = tr('heard.tooLong')
        }
      }

      useEffect(() => {
        mounted.current = true
        return () => { mounted.current = false }
      }, [])

      useEffect(() => {
        if (!wakeDirty && currentWake !== null) setWakeDraft(currentWake)
      }, [currentWake, wakeDirty])

      const currentModelRoot = state && state.asrModel
        ? (state.asrModel.localModelRoot || state.asrModel.defaultLocalModelRoot || '')
        : ''
      useEffect(() => {
        if (!importRootDirty && currentModelRoot) setImportRootDraft(currentModelRoot)
      }, [currentModelRoot, importRootDirty])

      useEffect(() => {
        if (!clearArmed) return undefined
        const timer = setTimeout(() => setClearArmed(false), 5000)
        return () => clearTimeout(timer)
      }, [clearArmed])

      async function control(action, options = {}) {
        // Stop may pre-empt a pending start. Other control requests are
        // serialized so a double click cannot enqueue two operations.
        if (serviceBusy === action || (serviceBusy && action !== 'stop')) return
        setServiceBusy(action)
        setServiceError('')
        try {
          const payload = options.background === true ? { action, background: true } : { action }
          const data = await postJson('/control', payload, options.timeoutMs ?? (options.background ? 15000 : 30000))
          if (!mounted.current) return
          if (data.state) setState(data.state)
        } catch (error) {
          if (mounted.current) setServiceError(errorMessage(error))
        } finally {
          if (mounted.current) setServiceBusy(current => (current === action ? '' : current))
        }
      }

      async function saveSettings(patch, key) {
        if (savingKey) return false
        setSavingKey(key)
        setSettingsError('')
        try {
          const data = await postJson('/control', { action: 'configure', ...patch }, 20000)
          if (!mounted.current) return true
          if (data.state) setState(data.state)
          return true
        } catch (error) {
          if (mounted.current) setSettingsError(errorMessage(error))
          return false
        } finally {
          if (mounted.current) setSavingKey('')
        }
      }

      async function toggleSetting(key) {
        if (!settings || savingKey) return
        await saveSettings({ [key]: !settings[key] }, key)
      }

      async function clearMemory() {
        if (savingKey) return
        if (!clearArmed) {
          setClearArmed(true)
          return
        }
        setClearArmed(false)
        setSavingKey('clearMemory')
        setMemoryError('')
        try {
          const data = await postJson('/control', { action: 'clear_memory' }, 20000)
          if (!mounted.current) return
          if (data.state) setState(data.state)
        } catch (error) {
          if (mounted.current) setMemoryError(errorMessage(error))
        } finally {
          if (mounted.current) setSavingKey('')
        }
      }

      async function saveAsrModel(value) {
        if (!value || asrSaving) return
        setAsrSaving(true)
        setAsrError('')
        setAsrNotice('')
        try {
          const data = await postJson('/control', { action: 'configure', asrModel: value }, 20000)
          if (!mounted.current) return
          if (data.state) setState(data.state)
          setPreviewModelId(value)
        } catch (error) {
          if (mounted.current) setAsrError(errorMessage(error))
        } finally {
          if (mounted.current) setAsrSaving(false)
        }
      }

      async function scanImportRoot(event) {
        if (event) event.preventDefault()
        if (importingKey) return
        const rootDir = importRootDraft.trim()
        setImportingKey('root')
        setAsrError('')
        setAsrNotice('')
        try {
          const data = await postJson('/control', { action: 'import_models', rootDir }, 30000)
          if (!mounted.current) return
          if (data.state) setState(data.state)
          setImportRootDirty(false)
          const count = data.import && Array.isArray(data.import.imported) ? data.import.imported.length : 0
          setAsrNotice(count > 0 ? tr('asr.importOk', { count }) : tr('asr.importNone'))
        } catch (error) {
          if (mounted.current) setAsrError(errorMessage(error))
        } finally {
          if (mounted.current) setImportingKey('')
        }
      }

      async function importSingleModel(modelId, rawPath) {
        if (importingKey) return
        setImportingKey(modelId)
        setAsrError('')
        setAsrNotice('')
        try {
          const data = await postJson('/control', { action: 'import_models', modelId, path: String(rawPath ?? '').trim() }, 30000)
          if (!mounted.current) return
          if (data.state) setState(data.state)
          const count = data.import && Array.isArray(data.import.imported) ? data.import.imported.length : 0
          if (count > 0) setAsrNotice(tr('asr.importOk', { count }))
        } catch (error) {
          if (mounted.current) setAsrError(errorMessage(error))
        } finally {
          if (mounted.current) setImportingKey('')
        }
      }

      async function submitWake(event) {
        event.preventDefault()
        if (!state || savingKey) return
        const next = wakeDraft.trim()
        const ok = await saveSettings({ wakeWord: next }, 'wakeWord')
        if (ok) {
          setWakeDirty(false)
          setWakeDraft(next)
        }
      }

      async function submitCommand(event) {
        event.preventDefault()
        const text = commandText.trim()
        if (!text || sending) return
        if (!ready) {
          setCommandError(tr('command.needService'))
          return
        }
        setSending(true)
        setCommandError('')
        try {
          const data = await postJson('/command', { text }, 15000)
          if (!mounted.current) return
          if (data.state) setState(data.state)
          setCommandText('')
        } catch (error) {
          if (mounted.current) setCommandError(errorMessage(error))
        } finally {
          if (mounted.current) setSending(false)
        }
      }

      function renderMicLine(trLocal, svc) {
        if (!svc || !svc.mic) return trLocal('service.micUnknown')
        if (svc.mic.disabled) return trLocal('service.micDisabled')
        if (svc.mic.ok) return trLocal('service.micOk', { name: svc.mic.name || trLocal('service.mic') })
        if (svc.mic.error) return trLocal('service.micUnavailable')
        return trLocal('service.micUnknown')
      }

      function renderServiceCard() {
        if (!state) return null
        const micError = service && service.mic && service.mic.error
        const activeModelId = (service && service.model && service.model.id)
          || (state.asrModel && state.asrModel.activeId)
          || (state.asrModel && state.asrModel.selected)
          || null
        const activeModelText = activeModelId ? ASR_MODEL_TEXTS[activeModelId] : null
        const modelName = activeModelText
          ? tr(activeModelText.label)
          : ((service && service.model && service.model.name)
            || (state.asrModel && state.asrModel.activeName)
            || (state.asrModel && state.asrModel.selectedName)
            || service.modelLabel
            || '')
        const stopping = serviceBusy === 'stop' || phase === 'stopping'
        const startingPhase = !running && ['starting', 'loading_model', 'opening_mic'].includes(phase)
        const startBusy = serviceBusy === 'start' || serviceBusy === 'stop' || startingPhase
        const serviceIssue = serviceError || (service && service.error) || ''
        const isolation = state.mediaIsolation || null
        const isolationReferenceIssue = Boolean(
          running && isolation && isolation.enabled !== false && isolation.ok === true
            && isolation.speechBlocked === true
        )
        const isolationText = !isolation
          ? tr('service.mediaIsolationPending')
          : (isolation.enabled === false
            ? tr('service.mediaIsolationOff')
            : (isolation.ok && isolationReferenceIssue
              ? tr('service.mediaIsolationRecovering', {
                engine: isolation.engine || 'AEC',
                device: isolation.device || '—',
              })
              : (isolation.ok
                ? tr('service.mediaIsolationOk', {
                  engine: isolation.engine || 'AEC',
                  device: isolation.device || '—',
                  delay: Number.isFinite(isolation.delayMs) ? isolation.delayMs : '—',
                })
                : tr('service.mediaIsolationError', { error: isolation.error || '—' }))))
        const isolationIssue = Boolean(
          running && isolation && isolation.enabled !== false
            && (isolation.ok !== true || isolationReferenceIssue)
        )
        const programTag = state.programTag || null
        const lockedProgram = programTag && programTag.locked && programTag.name ? programTag.name : ''
        const lockedTarget = programTag && programTag.target ? programTag.target : ''
        const fgLabel = (programTag && programTag.foreground) || tr('tag.unknown')
        const programTagText = lockedProgram
          ? (lockedTarget
            ? tr('tag.programLockedTarget', { name: lockedProgram, target: lockedTarget })
            : tr('tag.programLocked', { name: lockedProgram }))
          : tr('tag.programUnlocked', { foreground: fgLabel })
        const tagPresets = [
          { value: '微信', labelKey: 'tag.presetWechat' },
          { value: '网易云音乐', labelKey: 'tag.presetNetease' },
          { value: '浏览器', labelKey: 'tag.presetBrowser' },
        ]
        return h('section', { className: 'skydive-card', 'aria-labelledby': 'skydive-service-title' },
          h('div', { className: 'skydive-card-head' },
            h('h2', { id: 'skydive-service-title', className: 'skydive-card-title' }, tr('service.title')),
            h(StatusChip, { tone: phaseTone(phase), label: phaseLabel(tr, phase) })),
          h('p', { className: 'skydive-small skydive-muted', style: { margin: '0 0 10px' } }, tr('service.hint')),
          h('dl', { className: 'skydive-kv' },
            h('dt', null, tr('service.mic')),
            h('dd', null, renderMicLine(tr, service)),
            h('dt', null, tr('service.model')),
            h('dd', null, modelName),
            h('dt', null, tr('service.llm')),
            h('dd', null, state.llm.available
              ? tr('service.llmReady', { label: state.llm.label })
              : tr('service.llmUnavailable')),
            h('dt', null, tr('service.mediaIsolation')),
            h('dd', null, isolationText),
            h('dt', null, tr('tag.programTitle')),
            h('dd', null, programTagText)),
          h('div', { className: 'skydive-tag-bar' },
            h('div', { className: 'skydive-tag-actions' },
              ...tagPresets.map(preset => h('button', {
                key: preset.value,
                type: 'button',
                className: `skydive-btn skydive-btn-sm${lockedProgram === preset.value ? ' skydive-btn-primary' : ''}`,
                disabled: savingKey !== '',
                onClick: () => saveSettings({ programTag: preset.value }, 'programTag'),
              }, tr(preset.labelKey))),
              h('button', {
                type: 'button',
                className: 'skydive-btn skydive-btn-sm',
                disabled: savingKey !== '' || !lockedProgram,
                onClick: () => saveSettings({ programTag: '' }, 'programTag'),
              }, tr('tag.clear'))),
            h('div', { className: 'skydive-settings-hint' }, tr('tag.programHint'))),
          micError ? h('div', { className: 'skydive-notice skydive-error', role: 'alert', style: { marginTop: 10 } }, micError) : null,
          isolationIssue
            ? h('div', { className: 'skydive-notice skydive-error', role: 'alert', style: { marginTop: 10 } },
              tr(isolation.ok && isolationReferenceIssue
                ? 'service.isolationReferenceWarning'
                : 'service.isolationWarning'))
            : null,
          serviceIssue ? h('div', { className: 'skydive-notice skydive-error', role: 'alert', style: { marginTop: 10 } },
            h('p', { className: 'skydive-error-title' }, tr('service.errorTitle')),
            serviceIssue) : null,
          h('div', { className: 'skydive-row', style: { marginTop: 12 } },
            running
              ? h('button', {
                type: 'button', className: 'skydive-btn', disabled: stopping,
                onClick: () => control('stop', { timeoutMs: 30000 }),
              }, stopping ? tr('service.stopping') : tr('service.stop'))
              : h('button', {
                type: 'button',
                className: 'skydive-btn skydive-btn-primary',
                disabled: startBusy,
                onClick: () => control('start', { background: true }),
              }, startBusy ? tr('service.starting') : tr('service.start')),
            running && micError
              ? h('button', {
                type: 'button', className: 'skydive-btn skydive-btn-primary',
                disabled: Boolean(serviceBusy),
                onClick: () => control('retry_mic', { timeoutMs: 15000 }),
              }, tr('service.retryMic'))
              : null))
      }

      function renderSpecPanel(option) {
        if (!option || !option.specs) return null
        const isEn = tr('nav') === 'Voice control'
        const specs = option.specs
        const gain = isEn ? specs.gainEn : specs.gainZh
        const latency = isEn ? specs.latencyEn : specs.latencyZh
        const accuracy = isEn ? specs.accuracyEn : specs.accuracyZh
        const size = isEn ? specs.sizeEn : specs.sizeZh
        const vram = isEn ? specs.vramEn : specs.vramZh
        const maxTokens = option.maxNewTokens || specs.maxNewTokens
        return h('div', { className: 'skydive-spec-box' },
          h('div', { className: 'skydive-spec-title' }, tr('asr.specTitle')),
          h('dl', { className: 'skydive-spec-kv' },
            h('dt', null, tr('asr.specGain')),
            h('dd', null, gain),
            h('dt', null, tr('asr.specLatency')),
            h('dd', null, latency),
            h('dt', null, tr('asr.specAccuracy')),
            h('dd', null, accuracy),
            h('dt', null, tr('asr.specSize')),
            h('dd', null, size),
            h('dt', null, tr('asr.specVram')),
            h('dd', null, vram),
            maxTokens ? h('dt', null, tr('asr.specMaxTokens')) : null,
            maxTokens ? h('dd', null, tr('asr.specMaxTokensValue', { tokens: maxTokens })) : null))
      }

      function renderModelCard() {
        if (!state || !settings || !state.asrModel) return null
        const asr = state.asrModel
        const custom = Boolean(asr.custom && asr.custom.name)
        const options = Array.isArray(asr.options) ? asr.options : []
        const optionalModels = options.filter(option => option.optional)
        const selectedId = custom ? '' : (settings.asrModel || asr.selected || '')
        const activeId = asr.activeId || (service && service.model && service.model.id) || null
        const inspectedId = previewModelId && options.some(o => o.id === previewModelId) ? previewModelId : selectedId
        const inspectedOption = options.find(o => o.id === inspectedId) || null
        const selectedText = selectedId ? ASR_MODEL_TEXTS[selectedId] : null
        const activeText = activeId ? ASR_MODEL_TEXTS[activeId] : null
        const activeLabel = activeId
          ? (activeText
            ? tr(activeText.label)
            : (asr.activeName || (service && service.model && service.model.name) || activeId))
          : ''
        const selectedLabel = selectedId
          ? (selectedText ? tr(selectedText.label) : selectedId)
          : (asr.selectedName || '')
        const pending = Boolean(!custom && activeId && selectedId && activeId !== selectedId)
        const serviceReady = Boolean(service && service.ready)
        const isEn = tr('nav') === 'Voice control'
        const body = []

        if (custom) {
          body.push(h('div', { key: 'custom', className: 'skydive-notice' },
            tr('asr.custom', { name: asr.custom.name })))
          body.push(h('p', { key: 'customHint', className: 'skydive-hint' }, tr('asr.customHint')))
        } else {
          body.push(h('select', {
            key: 'select',
            className: 'skydive-input',
            style: { marginTop: 0 },
            value: selectedId,
            'aria-label': tr('asr.select'),
            disabled: asrSaving || savingKey !== '' || serviceBusy === 'restart',
            onChange: event => saveAsrModel(event.target.value),
          }, options.map(option => {
            const text = ASR_MODEL_TEXTS[option.id]
            const label = text ? tr(text.label) : option.id
            return h('option', {
              key: option.id,
              value: option.id,
              disabled: !option.available,
            }, option.available ? label : `${label} · ${tr('asr.unavailable')}`)
          })))
          if (inspectedOption) {
            body.push(h('div', { key: 'specs' }, renderSpecPanel(inspectedOption)))
          }
          body.push(h('p', { key: 'hint', className: 'skydive-hint' },
            selectedText ? tr(selectedText.hint) : tr('asr.hint')))
          body.push(h('p', { key: 'applyHint', className: 'skydive-hint' }, tr('asr.hint')))

          if (optionalModels.length) {
            body.push(h('div', { key: 'importSection', className: 'skydive-import-section' },
              h('div', null,
                h('div', { className: 'skydive-settings-label' }, tr('asr.optionalTitle')),
                h('div', { className: 'skydive-settings-hint' }, tr('asr.optionalHint'))),
              h('form', { className: 'skydive-inline-form', style: { marginTop: 0 }, onSubmit: scanImportRoot },
                h('input', {
                  className: 'skydive-input',
                  type: 'text',
                  value: importRootDraft,
                  placeholder: tr('asr.importRootPlaceholder'),
                  'aria-label': tr('asr.importRootLabel'),
                  autoComplete: 'off',
                  spellCheck: false,
                  disabled: importingKey !== '',
                  onChange: event => {
                    setImportRootDraft(event.target.value)
                    setImportRootDirty(true)
                  },
                }),
                h('button', {
                  type: 'submit',
                  className: 'skydive-btn skydive-btn-sm',
                  disabled: importingKey !== '' || !importRootDraft.trim(),
                }, importingKey === 'root' ? tr('asr.importing') : tr('asr.importScan'))),
              optionalModels.map(option => {
                const text = ASR_MODEL_TEXTS[option.id]
                const label = text ? tr(text.label) : (option.label || option.id)
                const importInfo = option.importStatus || {}
                const currentPath = pathDrafts[option.id] !== undefined
                  ? pathDrafts[option.id]
                  : (option.localPath || '')
                const detail = importInfo.ok
                  ? [importInfo.quant || importInfo.backend, importInfo.sizeMb ? `${(importInfo.sizeMb / 1024).toFixed(2)} GB` : '']
                    .filter(Boolean).join(' · ')
                  : ''
                const specs = option.specs || {}
                return h('div', { key: option.id, className: 'skydive-llm-card' },
                  h('div', { className: 'skydive-llm-head' },
                    h('span', { className: 'skydive-llm-name' }, label),
                    h(StatusChip, {
                      tone: option.available ? 'ok' : (importInfo.configured ? 'warn' : 'idle'),
                      label: option.available ? tr('asr.imported', { detail: detail || 'OK' }) : tr('asr.notImported'),
                      small: true,
                    })),
                  h('dl', { className: 'skydive-spec-kv' },
                    h('dt', null, tr('asr.specGain')),
                    h('dd', null, isEn ? specs.gainEn : specs.gainZh),
                    h('dt', null, tr('asr.specLatency')),
                    h('dd', null, isEn ? specs.latencyEn : specs.latencyZh),
                    h('dt', null, tr('asr.specAccuracy')),
                    h('dd', null, isEn ? specs.accuracyEn : specs.accuracyZh),
                    h('dt', null, tr('asr.specSize')),
                    h('dd', null, isEn ? specs.sizeEn : specs.sizeZh),
                    h('dt', null, tr('asr.specVram')),
                    h('dd', null, isEn ? specs.vramEn : specs.vramZh)),
                  h('div', { className: 'skydive-inline-form', style: { marginTop: 2 } },
                    h('input', {
                      className: 'skydive-input',
                      type: 'text',
                      value: currentPath,
                      placeholder: tr('asr.importPathPlaceholder'),
                      'aria-label': label,
                      autoComplete: 'off',
                      spellCheck: false,
                      disabled: importingKey !== '',
                      onChange: event => {
                        const val = event.target.value
                        setPathDrafts(prev => ({ ...prev, [option.id]: val }))
                      },
                    }),
                    h('button', {
                      type: 'button',
                      className: 'skydive-btn skydive-btn-sm',
                      disabled: importingKey !== '',
                      onClick: () => importSingleModel(option.id, currentPath),
                    }, importingKey === option.id ? tr('asr.importing') : tr('asr.importOne')),
                    h('button', {
                      type: 'button',
                      className: `skydive-btn skydive-btn-sm${option.selected ? ' skydive-btn-primary' : ''}`,
                      disabled: !option.available || option.selected || asrSaving || savingKey !== '' || serviceBusy === 'restart',
                      onClick: () => saveAsrModel(option.id),
                    }, option.selected ? tr('asr.usingModel') : tr('asr.useModel'))),
                  importInfo.configured && !importInfo.ok && importInfo.error
                    ? h('div', { className: 'skydive-action-error' }, importInfo.error)
                    : null)
              })))
          }
        }

        if (service && service.running && activeLabel) {
          body.push(h('p', { key: 'active', className: 'skydive-memory-summary' },
            tr('asr.current', { model: activeLabel })))
        } else if (!service || !service.running) {
          body.push(h('p', { key: 'none', className: 'skydive-memory-summary' }, tr('asr.none')))
        }

        if (pending) {
          body.push(h('div', { key: 'pending', className: 'skydive-inline-note' },
            tr('asr.pending', { model: selectedLabel })))
          body.push(h('div', { key: 'restartRow', className: 'skydive-row', style: { marginTop: 10 } },
            h('button', {
              type: 'button',
              className: 'skydive-btn',
              disabled: !serviceReady || serviceBusy !== '' || asrSaving || savingKey !== '' || Boolean(state.activeId),
              onClick: () => control('restart', { timeoutMs: 90000 }),
            }, serviceBusy === 'restart' ? tr('asr.restarting') : tr('asr.restart'))))
        }
        if (asrNotice) {
          body.push(h('div', {
            key: 'notice', className: 'skydive-notice', role: 'status', style: { marginTop: 10 },
          }, asrNotice))
        }
        if (asrError) {
          body.push(h('div', {
            key: 'error', className: 'skydive-notice skydive-error', role: 'alert', style: { marginTop: 10 },
          }, asrError))
        }

        return h('section', { className: 'skydive-card', 'aria-labelledby': 'skydive-asr-title' },
          h('div', { className: 'skydive-card-head' },
            h('h2', { id: 'skydive-asr-title', className: 'skydive-card-title' }, tr('asr.title'))),
          ...body)
      }

      function renderSettingsCard() {
        if (!state || !settings) return null
        return h('section', { className: 'skydive-card', 'aria-labelledby': 'skydive-display-title' },
          h('div', { className: 'skydive-card-head' },
            h('h2', { id: 'skydive-display-title', className: 'skydive-card-title' }, tr('display.title'))),
          h('div', { className: 'skydive-settings-row' },
            h('div', null,
              h('div', { className: 'skydive-settings-label' }, tr('display.showTranscript')),
              h('div', { className: 'skydive-settings-hint' }, tr('display.showTranscriptHint'))),
            h(Switch, {
              label: tr('display.showTranscript'), checked: settings.showTranscript,
              disabled: savingKey !== '', onChange: () => toggleSetting('showTranscript'),
            })),
          h('div', { className: 'skydive-settings-row' },
            h('div', null,
              h('div', { className: 'skydive-settings-label' }, tr('display.overlay')),
              h('div', { className: 'skydive-settings-hint' }, tr('display.overlayHint'))),
            h(Switch, {
              label: tr('display.overlay'), checked: settings.overlay,
              disabled: savingKey !== '', onChange: () => toggleSetting('overlay'),
            })),
          h('div', { className: 'skydive-settings-row' },
            h('div', null,
              h('div', { className: 'skydive-settings-label' }, tr('display.cursorFollow')),
              h('div', { className: 'skydive-settings-hint' }, tr('display.cursorFollowHint'))),
            h(Switch, {
              label: tr('display.cursorFollow'), checked: Boolean(settings.cursorFollow),
              disabled: savingKey !== '', onChange: () => toggleSetting('cursorFollow'),
            })),
          h('div', { className: 'skydive-wake' },
            h('div', { className: 'skydive-settings-label' }, tr('display.wakeWord')),
            h('div', { className: 'skydive-settings-hint' }, tr('display.wakeWordHint')),
            h('form', { className: 'skydive-inline-form', onSubmit: submitWake },
              h('input', {
                className: 'skydive-input', type: 'text', value: wakeDraft, maxLength: WAKE_MAX,
                placeholder: tr('display.wakeWordPlaceholder'), 'aria-label': tr('display.wakeWord'),
                autoComplete: 'off', spellCheck: false, disabled: savingKey !== '',
                onChange: event => {
                  const value = event.target.value
                  setWakeDraft(value)
                  setWakeDirty(value.trim() !== (settings.wakeWord || ''))
                },
              }),
              h('button', {
                type: 'submit', className: 'skydive-btn', disabled: savingKey !== '' || !wakeDirty,
              }, savingKey === 'wakeWord' ? tr('display.saving') : tr('display.save')))),
          settingsError ? h('div', { className: 'skydive-notice skydive-error', role: 'alert', style: { marginTop: 10 } }, settingsError) : null)
      }

      function renderMemoryCard() {
        if (!state || !settings || !state.memory) return null
        const memory = state.memory
        const turnCount = Number(memory.turnCount) || 0
        const factCount = Number(memory.factCount) || 0
        const total = turnCount + factCount
        const memoryEnabled = Boolean(settings.memoryEnabled)
        const recentTurns = Array.isArray(memory.recentTurns) ? memory.recentTurns : []
        const facts = Array.isArray(memory.facts) ? memory.facts : []
        const body = []
        if (!memoryEnabled) {
          body.push(h('div', { key: 'disabled', className: 'skydive-notice', style: { marginTop: 10 } },
            tr('memory.disabledHint')))
        }
        body.push(h('p', { key: 'summary', className: 'skydive-memory-summary' },
          total > 0 ? tr('memory.summary', { turns: turnCount, facts: factCount }) : tr('memory.empty')))
        if (total > 0) {
          if (!showText) {
            body.push(h('p', { key: 'hidden', className: 'skydive-hint' }, tr('memory.hidden')))
          } else {
            if (facts.length) {
              body.push(h('div', { key: 'facts' },
                h('div', { className: 'skydive-memory-heading' }, tr('memory.factsTitle')),
                h('ul', { className: 'skydive-memory-list' }, facts.map((fact, index) => h('li', {
                  className: 'skydive-memory-item', key: `fact-${fact.ts ?? index}-${index}`,
                },
                h('span', { className: 'skydive-memory-time' }, formatTime(fact.ts)),
                h('span', { className: 'skydive-memory-text' }, fact.text))))))
            }
            if (recentTurns.length) {
              body.push(h('div', { key: 'turns' },
                h('div', { className: 'skydive-memory-heading' }, tr('memory.turnsTitle')),
                h('ul', { className: 'skydive-memory-list' }, recentTurns.map((turn, index) => h('li', {
                  className: 'skydive-memory-item', key: `turn-${turn.ts ?? index}-${index}`,
                },
                h('span', { className: 'skydive-memory-time' }, formatTime(turn.ts)),
                h('span', { className: 'skydive-memory-state' }, turn.ok ? tr('history.done') : tr('history.failed')),
                h('span', { className: 'skydive-memory-text' }, turn.text))))))
            }
          }
          body.push(h('div', { key: 'clear', className: 'skydive-row', style: { marginTop: 12 } },
            h('button', {
              type: 'button', className: 'skydive-btn', disabled: savingKey !== '',
              onClick: clearMemory,
            }, savingKey === 'clearMemory'
              ? tr('memory.busy')
              : (clearArmed ? tr('memory.clearConfirm') : tr('memory.clear')))))
        }
        if (memoryError) {
          body.push(h('div', {
            key: 'error', className: 'skydive-notice skydive-error', role: 'alert', style: { marginTop: 10 },
          }, memoryError))
        }
        return h('section', { className: 'skydive-card', 'aria-labelledby': 'skydive-memory-title' },
          h('div', { className: 'skydive-card-head' },
            h('h2', { id: 'skydive-memory-title', className: 'skydive-card-title' }, tr('memory.title'))),
          h('div', { className: 'skydive-settings-row' },
            h('div', null,
              h('div', { className: 'skydive-settings-label' }, tr('memory.enable')),
              h('div', { className: 'skydive-settings-hint' }, tr('memory.enableHint'))),
            h(Switch, {
              label: tr('memory.enable'), checked: memoryEnabled,
              disabled: savingKey !== '', onChange: () => toggleSetting('memoryEnabled'),
            })),
          ...body,
          h('p', { className: 'skydive-hint' }, tr('memory.voiceHint')))
      }

      function renderHeard() {
        if (!state) return null
        const hidden = !showText
        let label = ''
        let text = ''
        let note = ''
        let hiddenNote = ''
        const reason = lastHeard ? lastHeard.reason : null
        if (!hidden) {
          if (state.partial) {
            label = tr('heard.partial')
            text = state.partial
          } else if (lastHeard) {
            label = tr('heard.latest')
            text = lastHeard.text || ''
            if (reason === 'wake-miss') note = tr('heard.wakeMiss', { wake: wakeWord })
            else if (reason === 'wake-only') note = tr('heard.wakeOnly', { wake: wakeWord })
            else if (reason === 'too-long') note = tr('heard.tooLong')
          } else {
            text = tr('heard.empty')
          }
        } else if (lastHeard) {
          if (reason === 'wake-miss') hiddenNote = tr('heard.wakeMiss', { wake: wakeWord })
          else if (reason === 'wake-only') hiddenNote = tr('heard.wakeOnly', { wake: wakeWord })
          else if (reason === 'too-long') hiddenNote = tr('heard.tooLong')
        }
        const hint = wakeWord ? tr('heard.hint', { wake: wakeWord }) : tr('heard.hintNoWake')
        return h('section', { className: 'skydive-card', 'aria-labelledby': 'skydive-heard-title' },
          h('div', { className: 'skydive-card-head' },
            h('h2', { id: 'skydive-heard-title', className: 'skydive-card-title' }, tr('heard.title'))),
          hidden
            ? h('div', { className: 'skydive-heard-box' },
              h('div', { className: 'skydive-muted' }, tr('heard.hidden')),
              hiddenNote ? h('div', { className: 'skydive-inline-note' }, hiddenNote) : null)
            : h('div', { className: 'skydive-heard-box' },
              label ? h('div', { className: 'skydive-heard-label' }, label) : null,
              h('div', {
                className: `skydive-transcript${state.partial ? ' skydive-transcript-partial' : ''}`,
                style: !state.partial && lastHeard ? null : { fontWeight: 500, fontSize: 13, color: 'var(--dsw-alias-label-secondary)' },
              }, text),
              note ? h('div', { className: 'skydive-inline-note' }, note) : null),
          h('p', { className: 'skydive-hint' }, hint))
      }

      function renderCommandCard() {
        if (!state) return null
        return h('section', { className: 'skydive-card', 'aria-labelledby': 'skydive-command-title' },
          h('div', { className: 'skydive-card-head' },
            h('h2', { id: 'skydive-command-title', className: 'skydive-card-title' }, tr('command.title'))),
          h('form', { onSubmit: submitCommand },
            h('div', { className: 'skydive-inline-form', style: { marginTop: 0 } },
              h('input', {
                className: 'skydive-input', type: 'text', value: commandText, maxLength: COMMAND_MAX,
                placeholder: tr('command.placeholder'), 'aria-label': tr('command.title'),
                autoComplete: 'off', spellCheck: false, disabled: sending,
                onChange: event => setCommandText(event.target.value),
              }),
              h('button', {
                type: 'submit', className: 'skydive-btn skydive-btn-primary',
                disabled: sending || !ready || !commandText.trim(),
              }, sending ? tr('command.sending') : tr('command.send')))),
          commandError ? h('div', { className: 'skydive-notice skydive-error', role: 'alert', style: { marginTop: 10 } }, commandError) : null,
          h('p', { className: 'skydive-hint' }, ready ? tr('command.hint') : tr('command.needService')))
      }

      function renderActionRow(action, index) {
        return h('li', { className: 'skydive-action-row', key: index },
          h('span', { className: 'skydive-action-mark', 'data-ok': action.ok ? 'true' : 'false', 'aria-hidden': true }, action.ok ? '✓' : '✗'),
          h('span', { className: 'skydive-sr-only' }, action.ok ? tr('history.actionSuccess') : tr('history.actionFailed')),
          h('span', { className: 'skydive-action-main' },
            action.label || action.type,
            action.verified === false && action.ok ? h('span', { className: 'skydive-action-unverified' }, tr('history.actionUnverified')) : null,
            action.error ? h('div', { className: 'skydive-action-error' }, action.error) : null),
          Number.isFinite(action.ms)
            ? h('span', { className: 'skydive-action-meta' }, `${formatMs(action.ms)} ms`)
            : null)
      }

      function renderMetrics(metrics, hidden) {
        if (!metrics) return null
        const bits = []
        const asr = metrics.asr
        if (asr && Number.isFinite(asr.decodeMs)) {
          bits.push(tr('history.durationAsr', { ms: formatMs(asr.decodeMs) }))
        }
        if (asr && asr.refineUsed && Number.isFinite(asr.refineMs)) {
          bits.push(tr('history.durationRefine', { ms: formatMs(asr.refineMs) }))
        }
        if (asr && Number.isFinite(asr.endpointSilenceMs)) {
          bits.push(tr('history.durationEndpoint', { ms: formatMs(asr.endpointSilenceMs) }))
        }
        if (!hidden) {
          if (Number.isFinite(metrics.routeMs)) bits.push(tr('history.durationRule', { ms: formatMs(metrics.routeMs) }))
          if (Number.isFinite(metrics.llmMs)) bits.push(tr('history.durationLlm', { ms: formatMs(metrics.llmMs) }))
          if (Number.isFinite(metrics.actionMs)) bits.push(tr('history.durationActions', { ms: formatMs(metrics.actionMs) }))
        }
        if (Number.isFinite(metrics.totalMs)) bits.push(tr('history.durationTotal', { ms: formatMs(metrics.totalMs) }))
        if (asr && Number.isFinite(metrics.wallMs)) {
          const estimate = (Number(asr.endpointSilenceMs) || 0)
            + (Number(asr.finalizeMs) || 0)
            + metrics.wallMs
          bits.push(tr('history.durationAfterSpeech', { ms: formatMs(estimate) }))
        }
        if (!bits.length) return null
        return h('div', { className: 'skydive-metrics' }, bits.map((bit, index) => h('span', { key: index }, bit)))
      }

      function renderEntry(entry, hidden) {
        const tone = statusTone(entry.status)
        const header = h('div', { className: 'skydive-entry-head' },
          h(StatusChip, { tone: 'idle', label: entry.source === 'voice' ? tr('history.voice') : tr('history.typed'), small: true }),
          entry.planSource
            ? h(StatusChip, { tone: 'idle', label: tr(planSourceLabelKey(entry.planSource)), small: true })
            : null,
          entry.memoryUsed && entry.planSource !== 'memory'
            ? h(StatusChip, { tone: 'idle', label: tr('history.memoryUsed'), small: true })
            : null,
          h(StatusChip, { tone, label: statusLabel(tr, entry.status), small: true }),
          h('span', { className: 'skydive-entry-time' }, formatTime(entry.ts)))
        if (hidden) {
          const body = []
          if (entry.status === 'done' || entry.status === 'failed') {
            const count = Number.isFinite(entry.actionCount) ? entry.actionCount : 0
            body.push(h('div', { key: 'summary', className: 'skydive-muted skydive-small', style: { marginTop: 8 } },
              count > 0 ? tr('history.hiddenCount', { count }) : tr('history.hiddenNoAction')))
          }
          body.push(renderMetrics({
            asr: entry.asrMs !== null && entry.asrMs !== undefined ? {
              decodeMs: entry.asrMs,
              endpointSilenceMs: entry.endpointMs,
              finalizeMs: entry.finalizeMs,
              refineMs: entry.refineMs,
              refineUsed: entry.refineUsed === true,
            } : null,
            totalMs: entry.totalMs,
            wallMs: entry.wallMs,
          }, true))
          return h('article', { className: 'skydive-entry', key: entry.id }, header, ...body)
        }
        const details = []
        details.push(h('div', { className: 'skydive-entry-text', key: 'text' }, entry.text))
        if (entry.actions && entry.actions.length) {
          details.push(h('ul', { className: 'skydive-actions', key: 'actions', 'aria-label': tr('history.actions') },
            entry.actions.map((action, index) => renderActionRow(action, index))))
        }
        if (entry.reply) {
          details.push(h('div', { className: 'skydive-reply', key: 'reply' },
            h('span', { className: 'skydive-reply-label' }, tr('history.reply')),
            entry.reply))
        }
        if (entry.error && !(entry.actions || []).some(action => action.error === entry.error)) {
          details.push(h('div', { className: 'skydive-entry-error', key: 'error', role: 'alert' }, `${tr('history.error')}：${entry.error}`))
        }
        details.push(renderMetrics(entry.metrics, false))
        return h('article', { className: 'skydive-entry', key: entry.id }, header, ...details)
      }

      function renderHistoryCard() {
        if (!state) return null
        const entries = state.history || []
        return h('section', { className: 'skydive-card', 'aria-labelledby': 'skydive-history-title' },
          h('div', { className: 'skydive-card-head' },
            h('h2', { id: 'skydive-history-title', className: 'skydive-card-title' }, tr('history.title'))),
          !showText ? h('p', { className: 'skydive-notice', style: { marginBottom: entries.length ? 10 : 0 } }, tr('history.hidden')) : null,
          entries.length
            ? entries.map(entry => renderEntry(entry, !showText))
            : h('p', { className: 'skydive-muted', style: { margin: 0 } }, tr('history.empty')))
      }

      const headerProgramTag = state && state.programTag && state.programTag.locked && state.programTag.name
        ? state.programTag
        : null
      const currentTagLabel = state && state.tag && state.tag.name
        ? state.tag.name
        : tr('tag.unknown')
      const headerTagDisplay = headerProgramTag
        ? tr('tag.programLabel', {
          name: headerProgramTag.target
            ? `${headerProgramTag.name} · ${headerProgramTag.target}`
            : headerProgramTag.name,
        })
        : tr('tag.label', { name: currentTagLabel })
      const header = h('header', { className: 'skydive-header' },
        h('div', null,
          h('h1', { className: 'skydive-title' }, tr('title')),
          h('p', { className: 'skydive-subtitle' }, tr('subtitle'))),
        state
          ? h('div', { className: 'skydive-header-status' },
            h('span', { className: 'skydive-chip skydive-tag-chip' },
              headerProgramTag ? h(StatusDot, { tone: 'ok' }) : null,
              headerTagDisplay),
            h(StatusChip, { tone: phaseTone(phase), label: phaseLabel(tr, phase) }))
          : null)

      if (!state) {
        return h('div', { className: 'skydive-page' },
          h('style', null, PAGE_CSS),
          header,
          h('section', { className: 'skydive-card' },
            h('div', { className: pollError ? 'skydive-notice skydive-error' : 'skydive-muted', role: pollError ? 'alert' : undefined },
              pollError ? tr('loadFailed', { error: pollError }) : tr('loading'))))
      }

      return h('div', { className: 'skydive-page' },
        h('style', null, PAGE_CSS),
        h('div', { className: 'skydive-sr-only', role: 'status', 'aria-live': 'polite', 'aria-atomic': true },
          statusAnnouncement),
        h('div', { className: 'skydive-sr-only', role: 'status', 'aria-live': 'polite', 'aria-atomic': true },
          finalAnnouncement),
        header,
        pollError ? h('div', { className: 'skydive-notice skydive-error', role: 'alert' }, tr('connectionLost')) : null,
        h('div', { className: 'skydive-grid' },
          h('div', { className: 'skydive-col' },
            renderServiceCard(),
            renderModelCard(),
            renderSettingsCard(),
            renderMemoryCard()),
          h('div', { className: 'skydive-col' },
            renderHeard(),
            renderCommandCard(),
            renderHistoryCard())),
        h('footer', { className: 'skydive-footer' },
          h('p', null, tr('footer.privacy')),
          h('p', null, tr('footer.actions'))))
    }

    function Hud({ translate, t }) {
      const tr = makeTranslator(translate, t)
      const { state, setState } = usePluginState()
      const [busy, setBusy] = useState('')
      const [error, setError] = useState('')
      const [collapsed, setCollapsed] = useState(false)
      const mounted = useRef(true)

      useEffect(() => {
        mounted.current = true
        return () => { mounted.current = false }
      }, [])

      if (!state || !state.service || !state.settings || !state.settings.overlay) return null

      const service = state.service
      const errorMode = !service.running && (service.phase === 'error' || Boolean(service.error))
      if (!service.running && !errorMode) return null

      async function runControl(payload, timeout) {
        if (busy) return
        setBusy(payload.action)
        setError('')
        try {
          const data = await postJson('/control', payload, timeout)
          if (!mounted.current) return
          if (data.state) setState(data.state)
        } catch (failure) {
          if (mounted.current) setError(errorMessage(failure))
        } finally {
          if (mounted.current) setBusy(current => (current === payload.action ? '' : current))
        }
      }

      function shorten(value, max = 180) {
        const first = String(value ?? '').split(/\r?\n/)[0].trim()
        return first.length > max ? `${first.slice(0, max - 1)}…` : first
      }

      function actionButton(label, onClick, ariaLabel) {
        return h('button', {
          type: 'button',
          className: 'skydive-hud-btn',
          disabled: Boolean(busy),
          ...(ariaLabel ? { 'aria-label': ariaLabel } : {}),
          onClick,
        }, label)
      }

      if (errorMode) {
        const detail = shorten(service.error || tr('phase.error'))
        return h('div', { className: 'skydive-hud' },
          h('style', null, HUD_CSS),
          h('div', { className: 'skydive-hud-top' },
            h('span', { className: 'skydive-hud-dot', 'data-tone': 'error', 'aria-hidden': true }),
            h('div', { className: 'skydive-hud-main' },
              h('div', { className: 'skydive-hud-text' }, tr('overlay.error')),
              detail ? h('div', { className: 'skydive-hud-meta' }, detail) : null,
              error ? h('div', { className: 'skydive-hud-error', role: 'alert' }, error) : null)),
          h('div', { className: 'skydive-hud-actions' },
            actionButton(tr('overlay.retry'), () => runControl({ action: 'start', background: true }, 15000)),
            actionButton(tr('overlay.dismiss'), () => runControl({ action: 'stop' }, 30000))))
      }

      const showText = state.settings.showTranscript
      const wakeWord = state.settings.wakeWord
      const currentTag = state.tag && state.tag.name ? state.tag.name : tr('tag.unknown')
      const active = state.activeId
        ? (state.history || []).find(entry => entry.id === state.activeId)
        : null
      const latest = state.history && state.history.length ? state.history[0] : null
      const lastHeard = state.lastHeard
      const micError = service.mic && service.mic.error
      const phase = service.phase
      const shortStatus = active ? statusLabel(tr, active.status) : phaseLabel(tr, phase)

      if (collapsed) {
        return h('div', { className: 'skydive-hud skydive-hud-mini' },
          h('style', null, HUD_CSS),
          h('div', { className: 'skydive-hud-top' },
            h('span', { className: 'skydive-hud-dot', 'data-tone': phaseTone(phase), 'aria-hidden': true }),
            h('div', { className: 'skydive-hud-main' },
              h('div', { className: 'skydive-hud-text' }, tr('nav')),
              h('div', { className: 'skydive-hud-meta' }, shortStatus))),
          h('button', {
            type: 'button', className: 'skydive-hud-btn',
            onClick: () => setCollapsed(false),
          }, tr('overlay.expand')))
      }

      let tone = phaseTone(phase)
      let primary = phaseLabel(tr, phase)
      let meta = ''

      if (showText && state.partial) {
        primary = state.partial
        meta = tr('overlay.hearing')
        tone = 'ok'
      } else if (active) {
        if (showText && active.text) primary = active.text
        else primary = tr('overlay.hidden')
        const status = active.status
        meta = status === 'executing' ? tr('overlay.executing') : (status === 'queued' ? tr('history.queued') : tr('overlay.thinking'))
        tone = status === 'failed' ? 'error' : (status === 'done' ? 'ok' : 'warn')
      } else if (lastHeard) {
        if (showText) {
          primary = lastHeard.text || phaseLabel(tr, phase)
        } else {
          primary = tr('overlay.hidden')
        }
        if (lastHeard.reason === 'wake-miss') {
          meta = tr('heard.wakeMiss', { wake: wakeWord })
          tone = 'warn'
        } else if (lastHeard.reason === 'wake-only') {
          meta = tr('heard.wakeOnly', { wake: wakeWord })
          tone = 'warn'
        } else if (lastHeard.reason === 'too-long') {
          meta = tr('heard.tooLong')
          tone = 'warn'
        } else if (latest) {
          meta = statusLabel(tr, latest.status)
          tone = statusTone(latest.status)
        }
      }
      if (phase === 'mic_error') {
        meta = micError ? shorten(micError) : tr('phase.mic_error')
        tone = 'error'
      }
      const hudProgramTag = state.programTag && state.programTag.locked && state.programTag.name
        ? state.programTag
        : null
      const hudTagLabel = hudProgramTag
        ? tr('tag.programLabel', {
          name: hudProgramTag.target
            ? `${hudProgramTag.name} · ${hudProgramTag.target}`
            : hudProgramTag.name,
        })
        : tr('tag.label', { name: currentTag })
      const detail = [
        meta,
        hudTagLabel,
        wakeWord ? tr('overlay.wake', { wake: wakeWord }) : tr('overlay.noWake'),
      ].filter(Boolean).join(' · ')

      const controls = [
        actionButton(
          showText ? tr('overlay.hideText') : tr('overlay.showText'),
          () => runControl({ action: 'configure', showTranscript: !showText }, 20000),
        ),
      ]
      if (micError) {
        controls.push(actionButton(
          tr('service.retryMic'),
          () => runControl({ action: 'retry_mic' }, 15000),
        ))
      }
      controls.push(actionButton(
        tr('overlay.collapse'),
        () => { setError(''); setCollapsed(true) },
      ))
      controls.push(actionButton(
        tr('overlay.hide'),
        () => runControl({ action: 'configure', overlay: false }, 20000),
        tr('overlay.hideAria'),
      ))
      controls.push(actionButton(
        busy === 'stop' ? tr('service.stopping') : tr('overlay.stop'),
        () => runControl({ action: 'stop' }, 30000),
        tr('overlay.stopAria'),
      ))

      return h('div', { className: 'skydive-hud' },
        h('style', null, HUD_CSS),
        h('div', { className: 'skydive-hud-top' },
          h('span', { className: 'skydive-hud-dot', 'data-tone': tone, 'aria-hidden': true }),
          h('div', { className: 'skydive-hud-main' },
            h('div', { className: 'skydive-hud-text' }, primary),
            detail ? h('div', { className: 'skydive-hud-meta' }, detail) : null,
            error ? h('div', { className: 'skydive-hud-error', role: 'alert' }, error) : null)),
        h('div', { className: 'skydive-hud-actions' }, ...controls))
    }

    return {
      inject: ['slots', 'locale'],
      apply(ctx) {
        const translate = ctx.locale.bind(NS)
        ctx.effect(() => {
          const zh = ctx.locale.register(NS, 'zh', TEXTS.zh)
          const en = ctx.locale.register(NS, 'en', TEXTS.en)
          return () => {
            zh()
            en()
          }
        }, 'skydive-voice: client dictionaries')

        ctx.slots.inject('sidebar.panellist', () => ctx.slots.register({
          name: 'sidebar.panellist',
          id: 'skydive-voice',
          order: 26,
          label: () => translate('nav'),
        }, NavIcon))

        ctx.slots.inject('main', () => ctx.slots.register({
          name: 'main',
          key: 'skydive-voice',
          locale: NS,
          inject: () => ({ translate }),
        }, Page))

        ctx.slots.inject('shell.overlay', () => ctx.slots.register({
          name: 'shell.overlay',
          id: 'skydive-voice',
          order: 30,
          locale: NS,
          inject: () => ({ translate }),
        }, Hud))
      },
    }
  },
})
