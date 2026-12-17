/**
 * ASR model catalog for the Skydive voice plugin.
 *
 * All shipped models are X-ASR (Chinese/English Zipformer transducer) in int8
 * form.  Streaming variants trade latency for accuracy through their encoder
 * chunk size.  The hybrid option keeps the fast 160 ms stream for live partials
 * and adds an offline whole-utterance decode for the final command text.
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
    chunkMs: 160,
    files: STREAMING_MODEL_FILES,
    archive: 'sherpa-onnx-x-asr-160ms-streaming-zipformer-transducer-zh-en-int8-2026-06-05.tar.bz2',
  },
  {
    id: 'x-asr-480ms',
    name: 'X-ASR 480 ms',
    label: 'X-ASR 480 ms（平衡）',
    uiKey: 'balanced',
    dirName: 'x-asr-480ms-zh-en-int8',
    kind: 'streaming',
    chunkMs: 480,
    files: STREAMING_MODEL_FILES,
    archive: 'sherpa-onnx-x-asr-480ms-streaming-zipformer-transducer-zh-en-int8-2026-06-05.tar.bz2',
  },
  {
    id: 'x-asr-refine',
    name: 'X-ASR 160 ms + Offline',
    label: 'X-ASR 流式 + 离线整句（默认，最准确）',
    uiKey: 'refine',
    kind: 'hybrid',
    streamId: 'x-asr-160ms',
    refine: OFFLINE_MODEL,
    chunkMs: 160,
    archive: OFFLINE_MODEL.archive,
  },
]

export const DEFAULT_ASR_MODEL_ID = 'x-asr-refine'

export function getAsrModel(id) {
  return ASR_MODEL_CATALOG.find(model => model.id === id) ?? null
}

export function getDefaultAsrModel() {
  return getAsrModel(DEFAULT_ASR_MODEL_ID) ?? ASR_MODEL_CATALOG[0]
}

/** Return the streaming primary and optional offline refiner for a choice. */
export function resolveAsrModel(model) {
  if (!model) return null
  const stream = model.kind === 'hybrid' ? getAsrModel(model.streamId) : model
  if (!stream) return null
  return {
    id: model.id,
    name: model.name,
    label: model.label,
    uiKey: model.uiKey,
    kind: model.kind,
    chunkMs: model.chunkMs ?? stream.chunkMs,
    stream,
    refine: model.kind === 'hybrid' ? model.refine : null,
  }
}

export const ASR_MODEL_IDS = ASR_MODEL_CATALOG.map(model => model.id)
