import assert from 'node:assert/strict'
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { Readable } from 'node:stream'

import { apply } from '../index.js'

const dataDir = mkdtempSync(join(tmpdir(), 'skydive-import-data-'))
const modelRoot = mkdtempSync(join(tmpdir(), 'skydive-import-models-'))
const fakeLlama = join(modelRoot, 'llama-server.exe')
writeFileSync(fakeLlama, 'MZ')

// Create mock directories matching the D:\voicellm layout for all 3 LLM-ASR models.
const dirs = [
  ['Qwen3-ASR-1.7B-Q8', 'Qwen3-ASR-1.7B-Q8_0.gguf', 'mmproj-Qwen3-ASR-1.7B-BF16.gguf'],
  ['Qwen3-ASR-0.6B', 'Qwen3-ASR-0.6B-Q8_0.gguf', 'mmproj-Qwen3-ASR-0.6B-BF16.gguf'],
  ['GLM-ASR-Nano-2512-Q8', 'GLM-ASR-Nano-2512-q8_0.gguf', 'GLM-ASR-Nano-2512-f16.mmproj'],
]
for (const [sub, mainFile, mmprojFile] of dirs) {
  const full = join(modelRoot, sub)
  mkdirSync(full, { recursive: true })
  writeFileSync(join(full, mainFile), Buffer.alloc(1024))
  writeFileSync(join(full, mmprojFile), Buffer.alloc(512))
}

const cleanups = []
const tools = new Map()
const routes = new Map()

const ctx = {
  effect(callback) {
    const dispose = callback()
    if (typeof dispose === 'function') cleanups.push(dispose)
  },
  tools: {
    register(tool) {
      tools.set(tool.name, tool)
      return () => tools.delete(tool.name)
    },
  },
  systemPrompt: { section() { return () => {} } },
  webServer: {
    register(route) {
      routes.set(route.path, route)
      return () => routes.delete(route.path)
    },
  },
  get() { return undefined },
}

async function callRoute(method, subpath, body) {
  const route = routes.get('/skydive-api')
  const payload = body === undefined ? '' : JSON.stringify(body)
  const req = Readable.from(payload ? [Buffer.from(payload, 'utf8')] : [])
  req.method = method
  req.url = `/skydive-api${subpath}`
  req.headers = payload ? { 'content-type': 'application/json' } : {}
  let settle
  const done = new Promise(resolve => { settle = resolve })
  const res = {
    statusCode: 200,
    headers: {},
    headersSent: false,
    body: '',
    setHeader(name, value) { this.headers[name.toLowerCase()] = value },
    end(chunk) {
      this.headersSent = true
      this.body = chunk ? Buffer.from(chunk).toString('utf8') : ''
      settle()
    },
  }
  route.handler(req, res)
  await done
  return { status: res.statusCode, json: JSON.parse(res.body) }
}

try {
  apply(ctx, {
    dataDir,
    noMic: true,
    autoStart: false,
    llamaServerPath: fakeLlama,
  })

  // Before import: all 3 optional models expose full specs and maxNewTokens=128, but are not yet imported.
  let res = await callRoute('GET', '/state')
  assert.equal(res.status, 200)
  const before = Object.fromEntries(res.json.asrModel.options.map(o => [o.id, o]))
  for (const id of ['qwen3-asr-1.7b-q8', 'qwen3-asr-0.6b', 'glm-asr-nano-2512-q8']) {
    assert.equal(before[id].optional, true)
    assert.equal(before[id].available, false)
    assert.equal(before[id].maxNewTokens, 128)
    assert.ok(before[id].specs.gainZh && before[id].specs.latencyZh && before[id].specs.accuracyZh && before[id].specs.sizeZh && before[id].specs.vramZh)
  }

  // Scan & import root folder via HTTP API.
  res = await callRoute('POST', '/control', { action: 'import_models', rootDir: modelRoot })
  assert.equal(res.status, 200)
  assert.equal(res.json.ok, true)
  assert.equal(res.json.import.imported.length, 3, 'all 3 local models imported')
  const after = Object.fromEntries(res.json.state.asrModel.options.map(o => [o.id, o]))
  assert.equal(after['qwen3-asr-1.7b-q8'].available, true)
  assert.equal(after['qwen3-asr-0.6b'].available, true)
  assert.equal(after['glm-asr-nano-2512-q8'].available, true)
  assert.equal(after['glm-asr-nano-2512-q8'].importStatus.quant, 'Audio FP16 + LLM Q8_0')

  // Switching to an imported model persists cleanly.
  res = await callRoute('POST', '/control', { action: 'configure', asrModel: 'glm-asr-nano-2512-q8' })
  assert.equal(res.status, 200)
  assert.equal(res.json.state.settings.asrModel, 'glm-asr-nano-2512-q8')
  assert.equal(res.json.state.settings.llmAsrMaxNewTokens, 128)

  console.log('local import tests passed: pre-selection specs, root scan import, quant detection, max_new_tokens=128')
} finally {
  for (const dispose of cleanups.reverse()) dispose()
}
