/**
 * End-to-end integration test for sticky programTag, multi-turn WeChat context
 * persistence, LLM prompt session injection, and voice/HTTP program tag updates.
 */
import assert from 'node:assert/strict'
import { mkdtempSync, readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { Readable } from 'node:stream'

import { apply } from '../index.js'

const dataDir = mkdtempSync(join(tmpdir(), 'skydive-program-tag-'))
const cleanups = []
const tools = new Map()
const routes = new Map()
const llmInputs = []

const fakeLlm = {
  async *stream(options) {
    const text = options.messages?.[0]?.content?.[0]?.text ?? ''
    llmInputs.push(text)
    const commandLine = text.split(/\r?\n/).find(line => line.startsWith('用户说：')) ?? ''
    const command = commandLine.replace(/^用户说：/u, '')
    if (command === '今晚打游戏') {
      yield {
        type: 'text-delta',
        index: 0,
        text: '{"speak":"当前在微信，已经看到“今晚打游戏(7)”这个群，需要我点击打开吗？","actions":[]}',
      }
    } else {
      yield { type: 'text-delta', index: 0, text: '{"speak":"收到。","actions":[]}' }
    }
    yield { type: 'finish', reason: { kind: 'stop' } }
  },
  async prepareCall(config) {
    return {
      config: { ...config },
      stream: options => fakeLlm.stream({ ...config, ...options }),
    }
  },
}

function makeHostCtx() {
  const localTools = new Map()
  const localRoutes = new Map()
  const localCleanups = []
  const ctx = {
    effect(callback, label) {
      const result = callback()
      if (typeof result === 'function') localCleanups.push({ label, dispose: result })
    },
    tools: {
      register(tool) {
        localTools.set(tool.name, tool)
        return () => localTools.delete(tool.name)
      },
    },
    systemPrompt: { section: () => () => {} },
    webServer: {
      register(route) {
        localRoutes.set(route.path, route)
        return () => localRoutes.delete(route.path)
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
  return { ctx, localTools, localRoutes, localCleanups }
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

async function callRoute(routeMap, method, subpath, body) {
  const route = routeMap.get('/skydive-api')
  assert.ok(route)
  const payload = body === undefined ? '' : JSON.stringify(body)
  const req = Readable.from(payload ? [Buffer.from(payload, 'utf8')] : [])
  req.method = method
  req.url = `/skydive-api${subpath}`
  req.headers = payload ? { 'content-type': 'application/json' } : {}
  const { response, done } = makeResponse()
  route.handler(req, response)
  await done
  return { status: response.statusCode, json: JSON.parse(response.body) }
}

const wait = ms => new Promise(resolve => setTimeout(resolve, ms))

async function main() {
  const host1 = makeHostCtx()
  apply(host1.ctx, { port: 8941, noMic: true, autoStart: false, dataDir })
  for (const [k, v] of host1.localTools) tools.set(k, v)
  for (const [k, v] of host1.localRoutes) routes.set(k, v)
  cleanups.push(...host1.localCleanups)

  // 1. Initially unlocked.
  let state = (await callRoute(routes, 'GET', '/state')).json
  assert.equal(state.programTag.locked, false)
  assert.equal(state.programTag.name, null)
  assert.equal(state.tag.name, '未识别')

  // 2. Configure sticky programTag via HTTP /control (like clicking "微信" pill).
  let res = await callRoute(routes, 'POST', '/control', { action: 'configure', programTag: '微信' })
  assert.equal(res.status, 200)
  assert.equal(res.json.state.programTag.locked, true)
  assert.equal(res.json.state.programTag.name, '微信')
  assert.equal(res.json.state.tag.name, '微信')
  assert.equal(res.json.state.tag.locked, true)

  // 3. Start service and run Turn 1 ("今晚打游戏") -> LLM sees locked "微信" and observes group.
  const started = await tools.get('skydive_control').execute({ action: 'start' })
  assert.match(started, /程序标签：微信（已锁定/)

  const turn1 = await tools.get('skydive_command').execute({ text: '今晚打游戏' })
  assert.match(turn1, /今晚打游戏\(7\)/)
  assert.equal(llmInputs.length, 1)
  assert.match(llmInputs[0], /当前程序标签（已锁定.*）：微信/)

  state = (await callRoute(routes, 'GET', '/state')).json
  assert.equal(state.programTag.name, '微信')
  assert.equal(state.programTag.target, '今晚打游戏(7)')
  assert.equal(state.programTag.pendingAction?.target, '今晚打游戏(7)')

  // 3b. Privacy check: hiding transcript hides in-app target/pendingAction while keeping app tag.
  res = await callRoute(routes, 'POST', '/control', { action: 'configure', showTranscript: false })
  assert.equal(res.status, 200)
  assert.equal(res.json.state.programTag.name, '微信')
  assert.equal(res.json.state.programTag.target, null)
  assert.equal(res.json.state.programTag.pendingAction, null)
  res = await callRoute(routes, 'POST', '/control', { action: 'configure', showTranscript: true })
  assert.equal(res.status, 200)
  assert.equal(res.json.state.programTag.target, '今晚打游戏(7)')

  // 3c. Safety guard: disabling memory must prevent ambiguous referential WeChat sending.
  await tools.get('skydive_control').execute({ action: 'configure', memoryEnabled: false })
  const refused = await tools.get('skydive_command').execute({ text: '给刚才那个人发微信说我马上到' })
  assert.match(refused, /不能确定这条微信要发给谁/)
  assert.doesNotMatch(refused, /\n动作：/)
  await tools.get('skydive_control').execute({ action: 'configure', memoryEnabled: true })

  // 4. Verify memory.json persisted the session.
  const persisted = JSON.parse(readFileSync(join(dataDir, 'memory.json'), 'utf8'))
  assert.equal(persisted.session.programTag, '微信')
  assert.equal(persisted.session.target, '今晚打游戏(7)')

  // 5. Voice commands & HTTP clear_program_tag can switch/clear the sticky programTag directly.
  const switchVoice = await tools.get('skydive_command').execute({ text: '切换程序标签到浏览器' })
  assert.match(switchVoice, /程序标签已锁定为「浏览器」/)
  state = (await callRoute(routes, 'GET', '/state')).json
  assert.equal(state.programTag.name, '浏览器')
  assert.equal(state.programTag.target, null, 'switching program resets previous in-app target')

  const switchNetease = await tools.get('skydive_command').execute({ text: '锁定程序标签网易云' })
  assert.match(switchNetease, /程序标签已锁定为「网易云音乐」/)
  state = (await callRoute(routes, 'GET', '/state')).json
  assert.equal(state.programTag.name, '网易云音乐')

  const clearedHttp = await callRoute(routes, 'POST', '/control', { action: 'clear_program_tag' })
  assert.equal(clearedHttp.status, 200)
  assert.equal(clearedHttp.json.state.programTag.locked, false)

  await tools.get('skydive_command').execute({ text: '锁定程序标签微信' })
  const clearedVoice = await tools.get('skydive_command').execute({ text: '清除程序标签' })
  assert.match(clearedVoice, /已清除程序标签/)
  state = (await callRoute(routes, 'GET', '/state')).json
  assert.equal(state.programTag.locked, false)
  assert.equal(state.programTag.name, null)

  // 6. Lock back to 微信 via tool and confirm restart/reload restores it from memory.json,
  //    and clear_memory clears persisted session cleanly.
  const toolLock = await tools.get('skydive_control').execute({ action: 'configure', programTag: '微信' })
  assert.match(toolLock, /程序标签：微信（已锁定/)
  await tools.get('skydive_control').execute({ action: 'stop' })

  const host2 = makeHostCtx()
  apply(host2.ctx, { port: 8949, noMic: true, autoStart: false, dataDir })
  cleanups.push(...host2.localCleanups)
  const reloaded = (await callRoute(host2.localRoutes, 'GET', '/state')).json
  assert.equal(reloaded.programTag.locked, true)
  assert.equal(reloaded.programTag.name, '微信')

  const clearedMem = await callRoute(host2.localRoutes, 'POST', '/control', { action: 'clear_memory' })
  assert.equal(clearedMem.status, 200)
  assert.equal(clearedMem.json.state.memory.turnCount, 0)
  assert.equal(clearedMem.json.state.programTag.locked, false)

  console.log('program-tag integration test passed')
}

try {
  await main()
} catch (error) {
  console.error('program-tag test failed:', error)
  process.exitCode = 1
} finally {
  for (const { dispose } of cleanups.reverse()) {
    try {
      const r = dispose()
      if (r && typeof r.then === 'function') await r
    } catch { /* ignore */ }
  }
  await wait(400)
}
