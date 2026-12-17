/**
 * Integration harness around the Host plugin.  It stubs the Cordis services
 * used by the plugin, starts the real Python voice service with --no-mic, and
 * exercises the same tool functions and HTTP routes the runtime will call.
 */
import assert from 'node:assert/strict'
import { mkdtempSync, readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { Readable } from 'node:stream'

import { apply } from '../index.js'

const dataDir = mkdtempSync(join(tmpdir(), 'skydive-harness-'))
const cleanups = []
const tools = new Map()
const routes = new Map()
const prompts = []
let llmCalls = 0
let lastLLMInput = ''
const log = (...values) => console.log(...values)

const fakeLlm = {
  async *stream(options) {
    const text = options.messages?.[0]?.content?.[0]?.text ?? ''
    lastLLMInput = text
    const commandLine = text.split(/\r?\n/).find(line => line.startsWith('用户说：')) ?? ''
    const command = commandLine.replace(/^用户说：/u, '')
    if (command.includes('等待')) {
      yield { type: 'text-delta', index: 0, text: '{"speak":"好的，先等一下。","actions":[{"type":"wait","ms":120}]}' }
    } else if (command.includes('不支持')) {
      yield { type: 'text-delta', index: 0, text: '{"speak":"这个我还做不到。","actions":[]}' }
    } else {
      yield { type: 'text-delta', index: 0, text: '{"speak":"收到。","actions":[]}' }
    }
    yield { type: 'finish', reason: { kind: 'stop' } }
  },
  async prepareCall(config, _signal, _configure) {
    return {
      config: { ...config },
      stream: options => fakeLlm.stream({ ...config, ...options }),
    }
  },
}

const ctx = {
  effect(callback, label) {
    const result = callback()
    if (typeof result === 'function') cleanups.push({ label, dispose: result })
  },
  tools: {
    register(tool) {
      tools.set(tool.name, tool)
      return () => tools.delete(tool.name)
    },
  },
  systemPrompt: {
    section(section) {
      prompts.push(section)
      return () => {}
    },
  },
  webServer: {
    register(route) {
      routes.set(route.path, route)
      return () => routes.delete(route.path)
    },
  },
  get(service) {
    if (service === 'llm') return fakeLlm
    if (service === 'agentDefaultModel') {
      return { currentSelection: () => ({ provider: 'fake-provider', model: 'fake-model' }) }
    }
    return undefined
  },
}

function makeResponse() {
  let settle
  const done = new Promise(resolve => { settle = resolve })
  const response = {
    statusCode: 200,
    headers: {},
    headersSent: false,
    body: '',
    setHeader(name, value) { this.headers[name.toLowerCase()] = value },
    end(body) {
      this.headersSent = true
      this.body = body ? Buffer.from(body).toString('utf8') : ''
      settle(this)
    },
  }
  return { response, done }
}

async function callRoute(method, subpath, body) {
  const route = routes.get('/skydive-api')
  assert.ok(route, 'web route registered')
  const payload = body === undefined ? '' : JSON.stringify(body)
  const req = Readable.from(payload ? [Buffer.from(payload, 'utf8')] : [])
  req.method = method
  req.url = `/skydive-api${subpath}`
  req.headers = payload ? { 'content-type': 'application/json' } : {}
  const { response, done } = makeResponse()
  route.handler(req, response)
  await done
  let json = null
  try { json = JSON.parse(response.body) } catch { /* non-JSON */ }
  return { status: response.statusCode, json, body: response.body }
}

const tool = name => tools.get(name)
const wait = ms => new Promise(resolve => setTimeout(resolve, ms))

async function waitForEntry(id, timeoutMs = 8000) {
  const deadline = Date.now() + timeoutMs
  while (Date.now() < deadline) {
    const response = await callRoute('GET', '/state')
    assert.equal(response.status, 200)
    const entry = (response.json.history || []).find(item => item.id === id)
    if (entry && (entry.status === 'done' || entry.status === 'failed')) return { entry, response }
    await wait(100)
  }
  throw new Error(`entry ${id} did not finish in time`)
}

async function main() {
  apply(ctx, {
    port: 8921,
    noMic: true,
    autoStart: false,
    dataDir,
  })
  assert.ok(tools.has('skydive_control'), 'skydive_control registered')
  assert.ok(tools.has('skydive_command'), 'skydive_command registered')
  assert.ok(routes.has('/skydive-api'), 'route registered')
  assert.equal(routes.get('/skydive-api').auth, 'required', 'web route requires an authenticated peer')
  assert.equal(prompts.length, 1, 'prompt section registered')
  log('registration ok:', [...tools.keys()].join(', '))

  let response = await callRoute('GET', '/state')
  assert.equal(response.status, 200)
  assert.equal(response.json.service.running, false)
  assert.equal(response.json.tag.name, '未识别')
  assert.equal(response.json.mediaIsolation, null)
  assert.equal(response.json.settings.cursorFollow, true)
  const initialModelId = response.json.settings.asrModel
  assert.equal(initialModelId, response.json.asrModel.defaultId)
  assert.ok(response.json.asrModel.options.some(option => (
    option.id === initialModelId && option.available
  )), 'the default model files are available')

  // Persist display settings through the same operation the tool exposes.
  let result = await tool('skydive_control').execute({ action: 'configure', showTranscript: false, wakeWord: '小飞' })
  assert.match(result, /识别文字显示：隐藏/)
  response = await callRoute('GET', '/state')
  assert.equal(response.json.settings.showTranscript, false)
  assert.equal(response.json.llm.available, true)
  assert.equal(response.json.llm.label, 'fake-provider/fake-model')
  result = await tool('skydive_control').execute({ action: 'configure', showTranscript: true })
  assert.match(result, /识别文字显示：显示/)
  result = await tool('skydive_control').execute({ action: 'configure', cursorFollow: false })
  assert.match(result, /鼠标跟随窗口：关/)
  result = await tool('skydive_control').execute({ action: 'configure', cursorFollow: true })
  assert.match(result, /鼠标跟随窗口：开/)
  log('configure tool ok')

  result = await tool('skydive_command').execute({ text: '测试等待动作' })
  assert.match(result, /语音服务未启动/, 'typed commands do not auto-start the service')

  result = await tool('skydive_control').execute({ action: 'start' })
  assert.match(result, /正在聆听|未启用麦克风|麦克风不可用/, `start status: ${result}`)
  response = await callRoute('GET', '/state')
  assert.equal(response.json.service.running, true)
  assert.equal(response.json.service.phase, 'idle')
  assert.equal(response.json.settings.showTranscript, true)
  assert.equal(response.json.service.model.id, initialModelId)
  assert.equal(response.json.service.model.kind, 'hybrid', 'the default model uses offline final refinement')
  assert.equal(response.json.service.model.refine.ready, true, 'the offline refine model loaded')
  assert.equal(response.json.asrModel.activeId, initialModelId)
  assert.equal(typeof response.json.tag.name, 'string')
  assert.equal(response.json.mediaIsolation.enabled, false, 'test mode does not open the microphone or loopback')
  assert.match(response.json.mediaIsolation.error, /测试模式/)
  assert.equal(response.json.mediaIsolation.speechBlocked, false)
  result = await tool('skydive_control').execute({ action: 'configure', cursorFollow: false })
  assert.match(result, /鼠标跟随窗口：关/)
  response = await callRoute('GET', '/state')
  assert.equal(response.json.cursorFollow.requested, false)
  result = await tool('skydive_control').execute({ action: 'configure', cursorFollow: true })
  assert.match(result, /鼠标跟随窗口：开/)
  response = await callRoute('GET', '/state')
  assert.equal(response.json.cursorFollow.requested, true)
  log('start tool ok; llm route:', response.json.llm.label)

  result = await tool('skydive_command').execute({ text: '测试等待动作' })
  assert.match(result, /状态：完成/, `LLM action result: ${result}`)
  assert.match(result, /等待 120 毫秒/, 'service executed the wait action')
  assert.equal(llmCalls, 1, 'the unmatched request used the model planner')
  assert.match(lastLLMInput, /当前标签：/, 'the model receives the current foreground tag')

  // The fake generator does not increment llmCalls itself; count through a wrapper.
  result = await tool('skydive_command').execute({ text: '测试不支持的情况' })
  assert.match(result, /状态：完成/)
  assert.match(result, /这个我还做不到/)
  assert.match(lastLLMInput, /历史上下文/, 'previous requests are passed as bounded model context')
  assert.equal(llmCalls, 2)
  log('typed LLM + rule-independent paths ok')

  // Rule path with a guaranteed failure (WeChat is not installed on this host).
  result = await tool('skydive_command').execute({ text: '给张三发微信说我晚点到' })
  assert.match(result, /状态：失败/)
  assert.match(result, /微信/)
  log('rule path reached executor and returned a readable failure')

  // Long-term memory: explicit facts, direct queries, and the off switch.
  result = await tool('skydive_command').execute({ text: '记住我喜欢用网易云音乐' })
  assert.match(result, /状态：完成/, `remember result: ${result}`)
  assert.match(result, /规划：长记忆/)
  response = await callRoute('GET', '/state')
  assert.equal(response.json.settings.memoryEnabled, true)
  assert.equal(response.json.memory.enabled, true)
  assert.equal(response.json.memory.factCount, 1)
  assert.match(response.json.memory.facts[0].text, /网易云音乐/)
  const savedMemory = JSON.parse(readFileSync(join(dataDir, 'memory.json'), 'utf8'))
  assert.equal(savedMemory.facts.length, 1, 'facts are written to the local memory file')
  assert.ok(savedMemory.turns.length >= 1, 'completed commands are written to the local memory file')
  result = await tool('skydive_command').execute({ text: '你记住了什么' })
  assert.match(result, /网易云音乐/, 'a follow-up reads the saved fact')
  result = await tool('skydive_control').execute({ action: 'configure', memoryEnabled: false })
  assert.match(result, /长记忆：已关闭/)
  result = await tool('skydive_command').execute({ text: '你记住了什么' })
  assert.match(result, /长记忆当前已关闭/)
  result = await tool('skydive_command').execute({ text: '给刚才那个人发微信说我马上到' })
  assert.match(result, /状态：完成/)
  assert.match(result, /不能确定这条微信要发给谁/)
  assert.doesNotMatch(result, /\n动作：/, 'an unresolved referential contact must not reach the executor')
  result = await tool('skydive_control').execute({ action: 'configure', memoryEnabled: true })
  assert.match(result, /长记忆：启用/)
  log('long-term memory store/query/disable ok')

  // HTTP command route and the hidden-text projection.
  response = await callRoute('POST', '/control', { action: 'configure', showTranscript: false })
  assert.equal(response.status, 200)
  response = await callRoute('POST', '/command', { text: '测试等待动作' })
  assert.equal(response.status, 200)
  assert.equal(response.json.entry.text, undefined, 'hidden projection omits command text')
  assert.ok(Array.isArray(response.json.entry.actionTypes))
  const queuedId = response.json.entry.id
  const state = response.json.state
  assert.equal(state.lastHeard, null)
  assert.equal(state.partial, null)
  assert.ok(state.memory.factCount >= 1)
  assert.equal(state.memory.recentTurns.length, 0, 'hidden projection omits memory requests')
  assert.equal(state.memory.facts.length, 0, 'hidden projection omits saved facts')
  assert.ok(state.history.every(item => !('text' in item)))
  const finished = await waitForEntry(queuedId)
  assert.equal(finished.entry.status, 'done')
  assert.equal(llmCalls, 3)
  log('HTTP command route + hidden transcript projection ok')

  response = await callRoute('POST', '/control', { action: 'configure', showTranscript: true })
  assert.equal(response.status, 200)
  response = await callRoute('POST', '/control', { action: 'stop' })
  assert.equal(response.status, 200)
  assert.equal(response.json.state.service.running, false)

  // Start and stop through the HTTP control plane as the UI does.
  const startBegan = Date.now()
  response = await callRoute('POST', '/control', { action: 'start', background: true })
  assert.equal(response.status, 200, response.body)
  assert.equal(response.json.state.service.running, true)
  assert.ok(Date.now() - startBegan < 1000, 'background start returns before the model loads')
  let readyState = null
  for (let i = 0; i < 100; i += 1) {
    const polled = await callRoute('GET', '/state')
    readyState = polled.json
    if (readyState.service.ready === true) break
    await wait(100)
  }
  assert.equal(readyState.service.ready, true, 'background start eventually becomes ready')
  assert.equal(readyState.service.running, true)
  response = await callRoute('POST', '/control', { action: 'retry_mic' })
  assert.equal(response.status, 200, response.body)
  response = await callRoute('POST', '/control', { action: 'configure', asrModel: 'x-asr-160ms' })
  assert.equal(response.status, 200, response.body)
  assert.equal(response.json.state.settings.asrModel, 'x-asr-160ms')
  assert.equal(response.json.state.asrModel.activeId, initialModelId, 'a running service keeps its loaded model')
  assert.equal(response.json.state.service.model.id, initialModelId)
  response = await callRoute('POST', '/control', { action: 'restart' })
  assert.equal(response.status, 200, response.body)
  assert.equal(response.json.state.service.ready, true)
  assert.equal(response.json.state.service.model.id, 'x-asr-160ms')
  assert.equal(response.json.state.asrModel.activeId, 'x-asr-160ms')
  response = await callRoute('POST', '/control', { action: 'stop' })
  assert.equal(response.status, 200)
  assert.equal(response.json.state.service.running, false)
  log('HTTP start/stop control plane ok')

  response = await callRoute('POST', '/control', { action: 'clear_memory' })
  assert.equal(response.status, 200, response.body)
  assert.equal(response.json.state.memory.turnCount, 0)
  assert.equal(response.json.state.memory.factCount, 0)
  response = await callRoute('GET', '/state')
  assert.equal(response.json.memory.turnCount, 0)
  log('long-term memory clear ok')

  assert.equal(llmCalls, 3)
  response = await callRoute('GET', '/state')
  assert.equal(response.json.service.running, false)
  await wait(100)
}

try {
  // Wrap the fake stream so the test can see how often the Host really calls it.
  const originalStream = fakeLlm.stream
  fakeLlm.stream = async function* counted(options) {
    llmCalls += 1
    yield* originalStream.call(this, options)
  }
  await main()
  log('HOST HARNESS PASSED')
} catch (error) {
  console.error('HOST HARNESS FAILED:', error)
  process.exitCode = 1
} finally {
  for (const { label, dispose } of cleanups.reverse()) {
    try {
      const result = dispose()
      if (result && typeof result.then === 'function') await result
    } catch (error) {
      console.error('cleanup failed', label, error)
    }
  }
  // The Host service child is stopped by the plugin cleanup effect; give it a
  // moment to exit and flush its log before the process exits.
  await wait(500)
}
