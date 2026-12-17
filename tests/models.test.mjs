import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { join } from 'node:path'

import {
  ASR_MODEL_CATALOG, ASR_MODEL_IDS, DEFAULT_ASR_MODEL_ID, LLM_ASR_DEFAULT_MAX_NEW_TOKENS,
  LLM_ASR_MODEL_IDS, getAsrModel, isLlmAsrModel, resolveAsrModel,
} from '../lib/models.js'

const modelsDir = join(import.meta.dirname, '..', 'models')
const ids = ASR_MODEL_CATALOG.map(model => model.id)
assert.equal(new Set(ids).size, ids.length, 'model ids are unique')
assert.ok(getAsrModel(DEFAULT_ASR_MODEL_ID), 'default model exists')
assert.deepEqual(ASR_MODEL_IDS, [
  'x-asr-160ms',
  'x-asr-480ms',
  'x-asr-refine',
  'qwen3-asr-1.7b-q8',
  'qwen3-asr-0.6b',
  'glm-asr-nano-2512-q8',
])
assert.deepEqual(LLM_ASR_MODEL_IDS, [
  'qwen3-asr-1.7b-q8',
  'qwen3-asr-0.6b',
  'glm-asr-nano-2512-q8',
])
assert.equal(DEFAULT_ASR_MODEL_ID, 'x-asr-refine', 'the accurate hybrid model is the default')
assert.equal(LLM_ASR_DEFAULT_MAX_NEW_TOKENS, 128, 'short desktop commands cap max_new_tokens at 128')

for (const model of ASR_MODEL_CATALOG) {
  const resolved = resolveAsrModel(model)
  assert.ok(resolved, `${model.id} resolves`)
  assert.ok(resolved.specs && resolved.specs.gainZh && resolved.specs.latencyZh && resolved.specs.accuracyZh && resolved.specs.sizeZh && resolved.specs.vramZh, `${model.id} has complete pre-selection specs`)
  assert.ok(resolved.stream.files.length > 0)
  for (const file of resolved.stream.files) {
    assert.ok(existsSync(join(modelsDir, resolved.stream.dirName, file)), `missing ${model.id} file ${file}`)
  }
  if (model.kind === 'hybrid') {
    assert.ok(resolved.refine, 'hybrid model has an offline refiner')
    for (const file of resolved.refine.files) {
      assert.ok(existsSync(join(modelsDir, resolved.refine.dirName, file)), `missing ${model.id} refiner file ${file}`)
    }
  } else if (model.kind === 'llm-refine') {
    assert.equal(isLlmAsrModel(model.id), true)
    assert.ok(resolved.refine && resolved.refine.engine === 'llm-asr')
    assert.equal(resolved.refine.maxNewTokens, 128)
  } else {
    assert.equal(resolved.refine, null)
  }
}

console.log('model catalog tests passed')
