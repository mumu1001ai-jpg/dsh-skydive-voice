/**
 * ASR model catalog for the Skydive voice plugin.
 *
 * Built-in models are X-ASR (Chinese/English Zipformer transducer) in int8
 * form.  Optional GPU LLM-ASR models (Qwen3-ASR-1.7B Q8, Qwen3-ASR-0.6B,
 * GLM-ASR-Nano-2512 Audio FP16 + LLM Q8_0) keep the lightweight 160 ms X-ASR
 * stream for instant live captions & endpoint detection and run whole-utterance
 * recognition on the local GPU with max_new_tokens capped at 128 for short
 * desktop voice commands.
 */

export const STREAMING_MODEL_FILES = [
  'encoder.int8.onnx',
  'decoder.onnx',
  'joiner.int8.onnx',
  'tokens.txt',
]

export const OFFLINE_MODEL_FILES = [
  'encoder-epoch-99-avg-1.int8.onnx',
  'decoder-epoch-99-avg-1.onnx',
  'joiner-epoch-99-avg-1.int8.onnx',
  'tokens.txt',
]

export const LLM_ASR_DEFAULT_MAX_NEW_TOKENS = 128
export const LLM_ASR_DEFAULT_ROOT = 'D:\\voicellm'

const OFFLINE_MODEL = {
  id: 'x-asr-offline',
  name: 'X-ASR Offline int8',
  label: 'X-ASR 离线整句模型（int8）',
  dirName: 'x-asr-offline-zh-en-int8',
  files: OFFLINE_MODEL_FILES,
  archive: 'sherpa-onnx-x-asr-zipformer-transducer-zh-en-int8-2026-06-03.tar.bz2',
}

export const ASR_MODEL_CATALOG = [
  {
    id: 'x-asr-160ms',
    name: 'X-ASR 160 ms',
    label: 'X-ASR 160 ms（极速）',
    uiKey: 'fast',
    dirName: 'x-asr-160ms-zh-en-int8',
    kind: 'streaming',
    engine: 'sherpa-onnx',
    optional: false,
    chunkMs: 160,
    files: STREAMING_MODEL_FILES,
    archive: 'sherpa-onnx-x-asr-160ms-streaming-zipformer-transducer-zh-en-int8-2026-06-05.tar.bz2',
    specs: {
      gainZh: '极低流式切片延迟，适合纯 CPU 轻薄本短指令（复杂口音准确率低于 480 ms 档）',
      gainEn: 'Lowest streaming chunk latency for CPU-only setups (higher CER than 480 ms on noisy speech).',
      latencyZh: '约 160–200 ms（纯流式切片）',
      latencyEn: '~160–200 ms (pure streaming chunk)',
      accuracyZh: '复杂场景 ~88.0%–90.6%（WenetSpeech CER 9.45% / 12.04%）',
      accuracyEn: '~88.0%–90.6% complex speech (WenetSpeech CER 9.45% / 12.04%)',
      sizeZh: '约 160 MB（int8 ONNX）',
      sizeEn: '~160 MB (int8 ONNX)',
      vramZh: '0 GB（纯 CPU 运行，占内存 ~260 MB）',
      vramEn: '0 GB VRAM (CPU only, ~260 MB RAM)',
      maxNewTokens: null,
    },
  },
  {
    id: 'x-asr-480ms',
    name: 'X-ASR 480 ms',
    label: 'X-ASR 480 ms（平衡）',
    uiKey: 'balanced',
    dirName: 'x-asr-480ms-zh-en-int8',
    kind: 'streaming',
    engine: 'sherpa-onnx',
    optional: false,
    chunkMs: 480,
    files: STREAMING_MODEL_FILES,
    archive: 'sherpa-onnx-x-asr-480ms-streaming-zipformer-transducer-zh-en-int8-2026-06-05.tar.bz2',
    specs: {
      gainZh: '当前纯流式平衡基准，无需独显即可稳定运行',
      gainEn: 'Balanced CPU streaming baseline with zero GPU requirement.',
      latencyZh: '约 480–520 ms（流式切片）',
      latencyEn: '~480–520 ms (streaming chunk)',
      accuracyZh: '复杂场景 ~90.7%–92.6%（WenetSpeech CER 7.38% / 9.31%）',
      accuracyEn: '~90.7%–92.6% complex speech (WenetSpeech CER 7.38% / 9.31%)',
      sizeZh: '约 160 MB（int8 ONNX）',
      sizeEn: '~160 MB (int8 ONNX)',
      vramZh: '0 GB（纯 CPU 运行，占内存 ~280 MB）',
      vramEn: '0 GB VRAM (CPU only, ~280 MB RAM)',
      maxNewTokens: null,
    },
  },
  {
    id: 'x-asr-refine',
    name: 'X-ASR 160 ms + Offline',
    label: 'X-ASR 流式 + 离线整句（默认，纯 CPU 最准）',
    uiKey: 'refine',
    kind: 'hybrid',
    engine: 'sherpa-onnx',
    optional: false,
    streamId: 'x-asr-160ms',
    refine: OFFLINE_MODEL,
    chunkMs: 160,
    archive: OFFLINE_MODEL.archive,
    specs: {
      gainZh: '较 480 ms 档错误率降低约 19%–23%，实时字幕更跟手且无需显卡',
      gainEn: '~19%–23% lower CER than 480 ms with faster live captions and zero GPU VRAM.',
      latencyZh: '实时预览 160 ms + 说完后离线整句约 80–150 ms',
      latencyEn: '160 ms live captions + ~80–150 ms offline CPU refine',
      accuracyZh: '复杂场景 ~92.8%–94.0%（WenetSpeech CER 5.96% / 7.20%）',
      accuracyEn: '~92.8%–94.0% complex speech (WenetSpeech CER 5.96% / 7.20%)',
      sizeZh: '约 320 MB（160 ms 流式 + 离线 int8 ONNX）',
      sizeEn: '~320 MB (160 ms streaming + offline int8 ONNX)',
      vramZh: '0 GB（纯 CPU 运行，占内存 ~450 MB）',
      vramEn: '0 GB VRAM (CPU only, ~450 MB RAM)',
      maxNewTokens: null,
    },
  },
  {
    id: 'qwen3-asr-1.7b-q8',
    name: 'Qwen3-ASR-1.7B (Q8)',
    label: 'Qwen3-ASR-1.7B（INT8 / Q8 量化 · 高精度多方言）',
    uiKey: 'qwen3_1_7b',
    kind: 'llm-refine',
    engine: 'llm-asr',
    family: 'qwen3-asr',
    preferQuant: 'q8',
    optional: true,
    streamId: 'x-asr-160ms',
    chunkMs: 160,
    maxNewTokens: LLM_ASR_DEFAULT_MAX_NEW_TOKENS,
    defaultSubdir: 'Qwen3-ASR-1.7B-Q8',
    matchTokens: ['qwen3-asr-1.7b', 'qwen3_asr_1.7b', 'qwen3-asr-1_7b', '1.7b'],
    specs: {
      gainZh: '较 X-ASR 480 ms 复杂场景字错率降低约 33%–37%，支持 22 种中文方言与 30 种外语，中英混说、歌名和专有名词显著更准',
      gainEn: '~33%–37% lower complex-speech CER vs X-ASR 480 ms; 22 Chinese dialects + 30 languages with strong code-switching.',
      latencyZh: '约 120–250 ms（GPU 整句短句，配合 160 ms 流式预览）',
      latencyEn: '~120–250 ms GPU short-sentence refine (+ 160 ms live preview)',
      accuracyZh: '标准普通话 ~98.5% / 复杂场景 ~94.1%–95.0%（CER 1.48% / 4.97%）',
      accuracyEn: '~98.5% Mandarin / ~94.1%–95.0% complex (CER 1.48% / 4.97%)',
      sizeZh: '约 2.6 GB（GGUF Q8_0 2.02 GB + Audio BF16 0.60 GB）',
      sizeEn: '~2.6 GB (GGUF Q8_0 2.02 GB + Audio BF16 0.60 GB)',
      vramZh: '约 2.9–3.4 GB 显存（max_new_tokens=128）',
      vramEn: '~2.9–3.4 GB VRAM (max_new_tokens=128)',
      maxNewTokens: LLM_ASR_DEFAULT_MAX_NEW_TOKENS,
    },
  },
  {
    id: 'qwen3-asr-0.6b',
    name: 'Qwen3-ASR-0.6B',
    label: 'Qwen3-ASR-0.6B（FP16 / Q8 · 轻量高速）',
    uiKey: 'qwen3_0_6b',
    kind: 'llm-refine',
    engine: 'llm-asr',
    family: 'qwen3-asr',
    preferQuant: 'q8',
    optional: true,
    streamId: 'x-asr-160ms',
    chunkMs: 160,
    maxNewTokens: LLM_ASR_DEFAULT_MAX_NEW_TOKENS,
    defaultSubdir: 'Qwen3-ASR-0.6B',
    matchTokens: ['qwen3-asr-0.6b', 'qwen3_asr_0.6b', 'qwen3-asr-0_6b', '0.6b'],
    specs: {
      gainZh: '较 X-ASR 480 ms 复杂场景字错率降低约 20%–26%，支持 22 种方言与中英混说，显存占用极低、响应最快',
      gainEn: '~20%–26% lower complex-speech CER vs X-ASR 480 ms; lowest GPU latency and smallest VRAM footprint.',
      latencyZh: '约 92–180 ms（GPU 整句短句，配合 160 ms 流式预览）',
      latencyEn: '~92–180 ms GPU short-sentence refine (+ 160 ms live preview)',
      accuracyZh: '标准普通话 ~98.0% / 复杂场景 ~93.1%–94.0%（CER 1.95% / 5.97%）',
      accuracyEn: '~98.0% Mandarin / ~93.1%–94.0% complex (CER 1.95% / 5.97%)',
      sizeZh: 'Q8 量化版约 1.1 GB（原版 FP16/BF16 约 1.8 GB）',
      sizeEn: '~1.1 GB (Q8) / ~1.8 GB (FP16/BF16)',
      vramZh: 'Q8 约 1.2–1.5 GB / 原版 FP16 约 2.0–2.5 GB（max_new_tokens=128）',
      vramEn: '~1.2–1.5 GB (Q8) / ~2.0–2.5 GB (FP16), max_new_tokens=128',
      maxNewTokens: LLM_ASR_DEFAULT_MAX_NEW_TOKENS,
    },
  },
  {
    id: 'glm-asr-nano-2512-q8',
    name: 'GLM-ASR-Nano-2512 (Audio FP16 + LLM Q8_0)',
    label: 'GLM-ASR-Nano-2512（Audio FP16 + LLM Q8_0 · 桌面短句/轻声优化）',
    uiKey: 'glm_nano',
    kind: 'llm-refine',
    engine: 'llm-asr',
    family: 'glm-asr-nano',
    preferQuant: 'q8',
    optional: true,
    streamId: 'x-asr-160ms',
    chunkMs: 160,
    maxNewTokens: LLM_ASR_DEFAULT_MAX_NEW_TOKENS,
    defaultSubdir: 'GLM-ASR-Nano-2512-Q8',
    matchTokens: ['glm-asr-nano', 'glm_asr_nano', 'glmasr', '2512'],
    specs: {
      gainZh: '专为桌面语音输入打磨，对办公室轻声/耳语、机械键盘噪音、中英术语及粤语等口音的识别稳定度大幅提升',
      gainEn: 'Tuned for desktop short dictation; excels on soft/whispered speech, keyboard noise, and Mandarin/Cantonese/English.',
      latencyZh: '约 100–180 ms（GPU 整句短句，配合 160 ms 流式预览）',
      latencyEn: '~100–180 ms GPU short-sentence refine (+ 160 ms live preview)',
      accuracyZh: '标准普通话 ~98%+ / 桌面多场景综合 ~95.9%（综合错误率 4.10%）',
      accuracyEn: '~98%+ Mandarin / ~95.9% multi-scenario desktop benchmark (4.10% avg error)',
      sizeZh: '约 2.8 GB（Audio FP16 1.25 GB + LLM Q8_0 1.58 GB，GGUF）',
      sizeEn: '~2.8 GB (Audio FP16 1.25 GB + LLM Q8_0 1.58 GB GGUF)',
      vramZh: '约 2.8–3.4 GB 显存（Audio FP16 + LLM Q8_0，max_new_tokens=128）',
      vramEn: '~2.8–3.4 GB VRAM (Audio FP16 + LLM Q8_0, max_new_tokens=128)',
      maxNewTokens: LLM_ASR_DEFAULT_MAX_NEW_TOKENS,
    },
  },
]

export const DEFAULT_ASR_MODEL_ID = 'x-asr-refine'

export function getAsrModel(id) {
  return ASR_MODEL_CATALOG.find(model => model.id === id) ?? null
}

export function getDefaultAsrModel() {
  return getAsrModel(DEFAULT_ASR_MODEL_ID) ?? ASR_MODEL_CATALOG[0]
}

export function isLlmAsrModel(modelOrId) {
  const model = typeof modelOrId === 'string' ? getAsrModel(modelOrId) : modelOrId
  return Boolean(model && model.kind === 'llm-refine')
}

/** Return the streaming primary and optional offline/LLM refiner for a choice. */
export function resolveAsrModel(model) {
  if (!model) return null
  const stream = (model.kind === 'hybrid' || model.kind === 'llm-refine')
    ? getAsrModel(model.streamId)
    : model
  if (!stream) return null
  let refine = null
  if (model.kind === 'hybrid') {
    refine = { ...model.refine, engine: 'sherpa-onnx' }
  } else if (model.kind === 'llm-refine') {
    refine = {
      id: model.id,
      name: model.name,
      label: model.label,
      engine: 'llm-asr',
      family: model.family,
      preferQuant: model.preferQuant || 'q8',
      maxNewTokens: model.maxNewTokens ?? LLM_ASR_DEFAULT_MAX_NEW_TOKENS,
      defaultSubdir: model.defaultSubdir,
      matchTokens: model.matchTokens || [],
    }
  }
  return {
    id: model.id,
    name: model.name,
    label: model.label,
    uiKey: model.uiKey,
    kind: model.kind,
    engine: model.engine || 'sherpa-onnx',
    optional: model.optional === true,
    chunkMs: model.chunkMs ?? stream.chunkMs,
    maxNewTokens: model.maxNewTokens ?? null,
    specs: model.specs || null,
    stream,
    refine,
  }
}

export const ASR_MODEL_IDS = ASR_MODEL_CATALOG.map(model => model.id)
export const LLM_ASR_MODEL_IDS = ASR_MODEL_CATALOG.filter(model => model.kind === 'llm-refine').map(model => model.id)
