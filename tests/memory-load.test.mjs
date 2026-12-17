/**
 * Verify that a fresh Host boot reads long-term memory from the prior process's
 * file.  This test never starts the service, so it does not touch a microphone.
 */
import assert from 'node:assert/strict'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { Readable } from 'node:stream'

import { apply } from '../index.js'

const dataDir = mkdtempSync(join(tmpdir(), 'skydive-memory-load-'))
const now = Date.now()
writeFileSync(join(dataDir, 'memory.json'), JSON.stringify({
  version: 1,
  updatedAt: now - 5000,
  turns: [{
    ts: now - 1000,
    source: 'voice',
    text: '在浏览器搜索杭州今天的天气',
    ok: true,
    planSource: 'rule',
    reply: '好，开始搜索。',
    actions: [{ type: 'search_web', query: '杭州今天的天气', engine: 'baidu', ok: true }],
  }],
  facts: [{ ts: now - 2000, text: '我喜欢用网易云音乐' }],
}), 'utf8')

const tools = new Map()
const routes = new Map()
const cleanups = []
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

apply(ctx, { dataDir, autoStart: false, noMic: true })
assert.equal(routes.get('/skydive-api')?.auth, 'required')
const status = await tools.get('skydive_control').execute({ action: 'status' })
assert.match(status, /长记忆：启用；已保存 1 条需求和 1 条记住的信息/u)

const request = Readable.from([])
request.method = 'GET'
request.url = '/skydive-api/state'
request.headers = {}
let body = ''
const response = {
  statusCode: 0,
  headers: {},
  headersSent: false,
  setHeader(name, value) { this.headers[name.toLowerCase()] = value },
  end(chunk) {
    this.headersSent = true
    body = chunk ? Buffer.from(chunk).toString('utf8') : ''
  },
}
await routes.get('/skydive-api').handler(request, response)
assert.equal(response.statusCode, 200)
const state = JSON.parse(body)
assert.equal(state.memory.factCount, 1)
assert.equal(state.memory.turnCount, 1)
assert.equal(state.memory.facts[0].text, '我喜欢用网易云音乐')
assert.match(state.memory.recentTurns[0].text, /杭州今天的天气/u)

for (const dispose of cleanups.reverse()) await dispose()
rmSync(dataDir, { recursive: true, force: true })
console.log('memory load test passed')
