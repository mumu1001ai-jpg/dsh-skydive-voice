import assert from 'node:assert/strict'

import {
  buildLLMMemoryContext, canonicalProgramTag, extractSessionUpdate, formatFacts, formatHistory,
  isAmbiguousWechatContact, parseMemoryDirective, parseProgramTagDirective, resolveMemoryUse, safeToRepeat,
} from '../lib/memory.js'

const now = Date.now()

// Explicit directives ------------------------------------------------------
assert.deepEqual(parseMemoryDirective('记住我喜欢用网易云音乐'), { kind: 'remember', text: '我喜欢用网易云音乐' })
assert.equal(parseMemoryDirective('请记住：我的常用联系人是张三').kind, 'remember')
assert.equal(parseMemoryDirective('记一下，我每天晚上八点听歌').kind, 'remember')
assert.equal(parseMemoryDirective('你记住了什么？').kind, 'listFacts')
assert.equal(parseMemoryDirective('你都记得什么？').kind, 'listFacts')
assert.equal(parseMemoryDirective('我让你记住了什么').kind, 'listFacts')
assert.equal(parseMemoryDirective('你记得我喜欢什么吗').kind, 'listFacts')
assert.deepEqual(parseMemoryDirective('我之前让你做了什么'), { kind: 'listHistory', scope: 'recent' })
assert.deepEqual(parseMemoryDirective('昨天让你做了什么'), { kind: 'listHistory', scope: 'yesterday' })
assert.deepEqual(parseMemoryDirective('你昨天让我做了什么'), { kind: 'listHistory', scope: 'yesterday' })
assert.deepEqual(parseMemoryDirective('今天做了什么'), { kind: 'listHistory', scope: 'today' })
assert.deepEqual(parseMemoryDirective('你刚才做了什么'), { kind: 'listHistory', scope: 'recent' })
assert.deepEqual(parseMemoryDirective('忘掉我喜欢用QQ音乐'), { kind: 'forget', text: '我喜欢用QQ音乐' })
assert.deepEqual(parseMemoryDirective('把刚才那条忘掉'), { kind: 'forget', text: '刚才那条' })
assert.deepEqual(parseMemoryDirective('清空所有记忆'), { kind: 'forgetAll' })
assert.equal(parseMemoryDirective('打开网易云音乐播放音乐'), null)
assert.equal(parseMemoryDirective('再来一次'), null)
assert.equal(parseMemoryDirective('记住'), null)

// Safe repeat classification ----------------------------------------------
assert.equal(safeToRepeat([]), true)
assert.equal(safeToRepeat([{ type: 'media', key: 'nexttrack' }]), true)
assert.equal(safeToRepeat([{ type: 'open_app', app: '记事本' }, { type: 'search_web', query: '天气' }]), true)
assert.equal(safeToRepeat([{ type: 'wechat_reply', contact: '张三', message: '到了' }]), false)
assert.equal(safeToRepeat([{ type: 'type_text', text: 'hello' }]), false)
assert.equal(safeToRepeat([{ type: 'press_key', keys: 'enter' }]), false)
assert.equal(safeToRepeat([{ type: 'ui_click', name: '删除' }]), false)
assert.equal(isAmbiguousWechatContact('刚才那个人'), true)
assert.equal(isAmbiguousWechatContact('刚才那位女士'), true)
assert.equal(isAmbiguousWechatContact('他'), true)
assert.equal(isAmbiguousWechatContact('张三'), false)

const memory = {
  turns: [
    {
      ts: now - 120000, text: '在浏览器搜索杭州今天的天气', ok: true,
      actions: [{ type: 'search_web', query: '杭州今天的天气', engine: 'bing', ok: true }],
    },
    {
      ts: now - 60000, text: '打开网易云音乐', ok: true,
      actions: [{ type: 'open_app', app: '网易云音乐', ok: true }],
    },
    {
      ts: now - 30000, text: '给张三发微信说我晚点到', ok: true,
      actions: [{ type: 'wechat_reply', contact: '张三', message: '我晚点到', ok: true }],
    },
  ],
  facts: [{ ts: now - 1000, text: '我喜欢用网易云音乐' }],
}

// Follow-ups resolved from prior requests ---------------------------------
const searchAgain = resolveMemoryUse('再搜一遍', memory)
assert.equal(searchAgain.type, 'plan')
assert.equal(searchAgain.planSource, 'memory')
assert.deepEqual(searchAgain.plan.actions, [{ type: 'search_web', query: '杭州今天的天气', engine: 'bing' }])

assert.deepEqual(resolveMemoryUse('搜索刚才那个', memory).plan.actions, [
  { type: 'search_web', query: '杭州今天的天气', engine: 'bing' },
])

const openLast = resolveMemoryUse('打开刚才那个应用', memory)
assert.equal(openLast.type, 'plan')
assert.deepEqual(openLast.plan.actions, [{ type: 'open_app', app: '网易云音乐' }])

const contact = resolveMemoryUse('给刚才那个人发微信说我马上到了', memory)
assert.equal(contact.type, 'rewrite')
assert.equal(contact.text, '给张三发微信说我马上到了')

// The latest turn is a message send, so automatic repeat must be refused.
assert.equal(resolveMemoryUse('再来一次', memory).type, 'reply')
const unsafeMemory = {
  turns: [{ ts: now, text: '给张三发微信说我晚点到', ok: true, actions: [{ type: 'wechat_reply', contact: '张三', message: '我晚点到' }] }],
}
assert.equal(resolveMemoryUse('再来一次', unsafeMemory).type, 'reply')
assert.match(resolveMemoryUse('再来一次', unsafeMemory).speak, /不会自动重复/u)
const safeRepeatMemory = {
  turns: [{ ts: now, text: '打开记事本', ok: true, actions: [{ type: 'open_app', app: '记事本' }] }],
}
const repeated = resolveMemoryUse('再来一次', safeRepeatMemory)
assert.equal(repeated.type, 'rewrite')
assert.equal(repeated.text, '打开记事本')
assert.equal(resolveMemoryUse('再小一点', { turns: [{ ts: now, text: '把音量调小一点', actions: [{ type: 'media', key: 'volumedown' }] }] }).plan.actions[0].key, 'volumedown')
assert.equal(resolveMemoryUse('再大一点', { turns: [{ ts: now, text: '把音量调小一点', actions: [{ type: 'media', key: 'volumedown' }] }] }).plan.actions[0].key, 'volumeup')
assert.equal(resolveMemoryUse('再大一点', { turns: [{ ts: now, text: '打开记事本', actions: [{ type: 'open_app', app: '记事本' }] }] }), null)
assert.equal(resolveMemoryUse('再搜一遍', { turns: [] }), null)

// Long-term context for a model call --------------------------------------
const longTurns = []
for (let i = 0; i < 12; i += 1) {
  longTurns.push({
    ts: now - (13 - i) * 60000,
    text: i === 2 ? '搜索杭州西湖的游玩路线' : `打开测试应用${i}`,
    ok: true,
    actions: [{ type: i === 2 ? 'search_web' : 'open_app', app: `测试应用${i}`, query: '杭州西湖的游玩路线' }],
  })
}
const longMemory = {
  turns: longTurns,
  facts: [{ ts: now - 50000, text: '我喜欢用网易云音乐' }],
}
const background = buildLLMMemoryContext('上次那个杭州西湖的路线再说一下', longMemory)
assert.equal(background.used, true)
assert.equal(background.context.recentTurns.length, 6)
assert.ok(background.context.relevantTurns.some(turn => turn.request.includes('杭州西湖')))
assert.ok(background.context.facts.some(fact => fact.text.includes('网易云')))
assert.equal(background.context.recentTurns.at(-1).actions[0].ok, undefined)
assert.equal(buildLLMMemoryContext('你好', { turns: [], facts: [] }).used, false)

// Formatting --------------------------------------------------------------
assert.match(formatFacts(memory.facts), /网易云音乐/u)
assert.match(formatFacts([]), /还没有/u)
assert.match(formatHistory(memory.turns, 'recent'), /杭州今天的天气/u)
assert.match(formatHistory([], 'recent'), /没有找到/u)

// Sticky programTag & multi-turn session context --------------------------
assert.equal(canonicalProgramTag('网易云'), '网易云音乐')
assert.equal(canonicalProgramTag('微信'), '微信')
assert.equal(canonicalProgramTag('chrome'), 'Google Chrome')
assert.deepEqual(parseProgramTagDirective('切换程序标签到微信'), { kind: 'setProgramTag', app: '微信' })
assert.deepEqual(parseProgramTagDirective('锁定程序标签网易云'), { kind: 'setProgramTag', app: '网易云音乐' })
assert.deepEqual(parseProgramTagDirective('清除程序标签'), { kind: 'clearProgramTag' })
assert.deepEqual(parseProgramTagDirective('取消程序标签'), { kind: 'clearProgramTag' })
assert.equal(parseProgramTagDirective('打开浏览器'), null)

// Reproduce user screenshot: Turn 1 observes "今晚打游戏(7)" in WeChat -> Turn 2 replies directly.
const sessionAfterTurn1 = extractSessionUpdate(
  { text: '今晚打游戏', reply: '当前在微信，已经看到“今晚打游戏(7)”这个群，需要我点击打开吗？' },
  [],
  { programTag: '微信', target: null, pendingAction: null, updatedAt: now - 1000 },
  now,
)
assert.equal(sessionAfterTurn1.programTag, '微信')
assert.equal(sessionAfterTurn1.target, '今晚打游戏(7)')
assert.equal(sessionAfterTurn1.pendingAction?.kind, 'ui_click')
assert.equal(sessionAfterTurn1.pendingAction?.target, '今晚打游戏(7)')

const followUpReply = resolveMemoryUse('回复这个回复是我用 AI 自己识别的', { turns: [] }, sessionAfterTurn1)
assert.equal(followUpReply?.type, 'plan')
assert.equal(followUpReply?.planSource, 'memory')
assert.deepEqual(followUpReply?.plan?.actions, [
  { type: 'wechat_reply', contact: '今晚打游戏(7)', message: '这个回复是我用 AI 自己识别的' },
])

const followUpSay = resolveMemoryUse('回复说我五分钟后到', { turns: [] }, sessionAfterTurn1)
assert.deepEqual(followUpSay?.plan?.actions, [
  { type: 'wechat_reply', contact: '今晚打游戏(7)', message: '我五分钟后到' },
])

const followUpGroup = resolveMemoryUse('给群里说今晚八点开黑', { turns: [] }, sessionAfterTurn1)
assert.deepEqual(followUpGroup?.plan?.actions, [
  { type: 'wechat_reply', contact: '今晚打游戏(7)', message: '今晚八点开黑' },
])

const confirmOpen = resolveMemoryUse('好', { turns: [] }, sessionAfterTurn1)
assert.equal(confirmOpen?.type, 'plan')
assert.deepEqual(confirmOpen?.plan?.actions, [
  { type: 'focus_app', app: '微信' },
  { type: 'ui_click', app: '微信', name: '今晚打游戏(7)' },
])

// Guard against false-positive hijacking on unrelated phrases or other contacts.
assert.equal(resolveMemoryUse('说明一下当前画面', { turns: [] }, sessionAfterTurn1), null)
assert.equal(resolveMemoryUse('发送邮件给老板', { turns: [] }, sessionAfterTurn1), null)
assert.equal(resolveMemoryUse('回复张三：你好', { turns: [] }, sessionAfterTurn1), null)

// Non-app actions preserve sticky programTag; explicit app switch updates it & clears old target.
const afterVolume = extractSessionUpdate(
  { text: '调大音量', reply: '好，调大音量。' },
  [{ type: 'media', key: 'volumeup', ok: true }],
  sessionAfterTurn1,
  now + 1000,
)
assert.equal(afterVolume.programTag, '微信')
assert.equal(afterVolume.target, '今晚打游戏(7)')

const afterBrowser = extractSessionUpdate(
  { text: '打开浏览器', reply: '好，打开浏览器。' },
  [{ type: 'open_app', app: '浏览器', ok: true }],
  afterVolume,
  now + 2000,
)
assert.equal(afterBrowser.programTag, '浏览器')
assert.equal(afterBrowser.target, null)
assert.equal(afterBrowser.pendingAction, null)

const afterNetease = extractSessionUpdate(
  { text: '打开网易云', reply: '好，打开网易云。' },
  [{ type: 'open_app', app: '网易云', ok: true }],
  afterBrowser,
  now + 3000,
)
assert.equal(afterNetease.programTag, '网易云音乐')

const llmSessionCtx = buildLLMMemoryContext('发消息', { turns: [], facts: [] }, sessionAfterTurn1)
assert.equal(llmSessionCtx.used, true)
assert.equal(llmSessionCtx.context.activeSession.programTag, '微信')
assert.equal(llmSessionCtx.context.activeSession.target, '今晚打游戏(7)')

console.log('memory tests passed')
