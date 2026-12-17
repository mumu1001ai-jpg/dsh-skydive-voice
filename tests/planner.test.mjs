import assert from 'node:assert/strict'

import {
  PlannerError, parseLLMPlan, planWithRules, stripWakeWord, validatePlanAction,
} from '../lib/planner.js'

const cases = [
  ['在浏览器搜索杭州今天的天气', 'browser-search', { type: 'search_web', query: '杭州今天的天气' }],
  ['帮我用谷歌搜索一下上海到北京的高铁', 'browser-search', { type: 'search_web', query: '上海到北京的高铁', engine: 'google' }],
  ['打开红果短剧看看评论', 'hongguo-comments', { type: 'open_comments', app: '红果短剧' }],
  ['给张三发微信说我晚点到', 'wechat-reply', { type: 'wechat_reply', contact: '张三', message: '我晚点到' }],
  ['微信回复李四，今天不去了', 'wechat-reply', { type: 'wechat_reply', contact: '李四', message: '今天不去了' }],
  ['下一首', 'next-track', { type: 'media', key: 'nexttrack' }],
  ['帮我切歌', 'next-track', { type: 'media', key: 'nexttrack' }],
  ['上一首', 'previous-track', { type: 'media', key: 'prevtrack' }],
  ['暂停音乐', 'pause-music', { type: 'pause_music' }],
  ['把音量调小一点', 'volume-down', { type: 'media', key: 'volumedown' }],
  ['打开网易云音乐播放音乐', 'music-play', { type: 'play_music', app: '网易云音乐' }],
  ['打开音乐软件并播放', 'music-play', { type: 'play_music' }],
  ['放首歌', 'music-play', { type: 'play_music' }],
  ['我想听歌', 'music-play', { type: 'play_music' }],
  ['继续播放', 'resume', { type: 'media', key: 'playpause' }],
  ['打开记事本', 'open-app', { type: 'open_app', app: '记事本' }],
  ['请打开微信', 'open-app', { type: 'open_app', app: '微信' }],
  ['打开浏览器', 'open-app', { type: 'open_app', app: '浏览器' }],
]

for (const [input, rule, expected] of cases) {
  const plan = planWithRules(input)
  assert.ok(plan, `expected a rule for ${input}`)
  assert.equal(plan.rule, rule, `rule for ${input}`)
  assert.deepEqual(plan.actions, [expected], `action for ${input}`)
}

assert.equal(planWithRules('播放周杰伦的晴天'), null, 'named songs need the LLM')

let wake = stripWakeWord('小飞，下一首', '小飞')
assert.equal(wake.matched, true)
assert.equal(wake.command, '下一首')
wake = stripWakeWord('晓飞 打开微信', '小飞')
assert.equal(wake.matched, true)
assert.equal(wake.command, '打开微信')
wake = stripWakeWord('打开微信', '小飞')
assert.equal(wake.matched, false)
wake = stripWakeWord('下一首', '')
assert.equal(wake.matched, true)
assert.equal(wake.command, '下一首')

const neteaseTag = { name: '网易云音乐', recognized: true }
let tagPlan = planWithRules('搜索青花瓷', { tag: neteaseTag })
assert.equal(tagPlan.rule, 'netease-search')
assert.deepEqual(tagPlan.actions[0], { type: 'search_music', query: '青花瓷', app: '网易云音乐' })
tagPlan = planWithRules('播放稻花香', { tag: neteaseTag })
assert.equal(tagPlan.rule, 'netease-play')
assert.deepEqual(tagPlan.actions[0], { type: 'search_music', query: '稻花香', app: '网易云音乐' })
tagPlan = planWithRules('在浏览器搜索青花瓷', { tag: neteaseTag })
assert.equal(tagPlan.actions[0].type, 'search_web', 'an explicit browser request wins over the current tag')
tagPlan = planWithRules('搜索青花瓷')
assert.equal(tagPlan.actions[0].type, 'search_web', 'without a music tag search still uses the browser')
tagPlan = planWithRules('搜索青花瓷', { tag: { name: '未识别', recognized: false } })
assert.equal(tagPlan.actions[0].type, 'search_web')
tagPlan = planWithRules('打开记事本', { tag: neteaseTag })
assert.equal(tagPlan.actions[0].type, 'open_app')

// Explicit NetEase song search/play works even when NetEase is NOT foreground,
// including LLM-ASR punctuation like commas and 《》 brackets.
let explicitSong = planWithRules('打开网易云音乐，搜索《稻花香》。')
assert.equal(explicitSong.rule, 'netease-explicit-search')
assert.deepEqual(explicitSong.actions, [{ type: 'search_music', query: '稻花香', app: '网易云音乐' }])
explicitSong = planWithRules('网易云播放青花瓷')
assert.equal(explicitSong.rule, 'netease-explicit-search')
assert.deepEqual(explicitSong.actions, [{ type: 'search_music', query: '青花瓷', app: '网易云音乐' }])
explicitSong = planWithRules('打开网易云音乐，播放音乐。')
assert.equal(explicitSong.rule, 'music-play')
assert.deepEqual(explicitSong.actions, [{ type: 'play_music', app: '网易云音乐' }])

// Sticky programTag takes precedence over transient "未识别" foreground tag.
const lockedNetease = planWithRules('搜索青花瓷', {
  tag: { name: '未识别', recognized: false },
  programTag: { name: '网易云音乐', locked: true },
})
assert.equal(lockedNetease.rule, 'netease-search')
assert.deepEqual(lockedNetease.actions, [{ type: 'search_music', query: '青花瓷', app: '网易云音乐' }])

const lockedWechatSwitch = planWithRules('切换到今晚打游戏的群', {
  tag: { name: '未识别', recognized: false },
  programTag: { name: '微信', locked: true },
})
assert.equal(lockedWechatSwitch.rule, 'wechat-switch-chat')
assert.deepEqual(lockedWechatSwitch.actions, [
  { type: 'focus_app', app: '微信' },
  { type: 'ui_click', app: '微信', name: '今晚打游戏' },
])

const switchOutToBrowser = planWithRules('打开浏览器', {
  tag: { name: '未识别', recognized: false },
  programTag: { name: '微信', locked: true },
})
assert.equal(switchOutToBrowser.rule, 'open-app')
assert.deepEqual(switchOutToBrowser.actions, [{ type: 'open_app', app: '浏览器' }])

const switchOutToNetease = planWithRules('打开网易云', {
  tag: { name: '未识别', recognized: false },
  programTag: { name: '微信', locked: true },
})
assert.equal(switchOutToNetease.rule, 'open-app')
assert.deepEqual(switchOutToNetease.actions, [{ type: 'open_app', app: '网易云' }])

const llm = parseLLMPlan('```json\n{"speak":"好","actions":[{"type":"open_app","app":"记事本"},{"type":"wait","ms":900},{"type":"press_key","keys":"ctrl+l"}]}\n```')
assert.equal(llm.speak, '好')
assert.equal(llm.actions.length, 3)
assert.deepEqual(llm.actions[2], { type: 'press_key', keys: 'ctrl+l' })
assert.deepEqual(validatePlanAction({ type: 'media', key: 'next' }), { type: 'media', key: 'nexttrack' })
assert.deepEqual(
  validatePlanAction({ type: 'search_music', query: '青花瓷', app: '网易云音乐' }),
  { type: 'search_music', query: '青花瓷', app: '网易云音乐' },
)

assert.throws(() => parseLLMPlan('not json'), PlannerError)
assert.throws(() => parseLLMPlan('{"speak":"x","actions":[{"type":"shell","cmd":"whoami"}]}'), PlannerError)
assert.throws(() => validatePlanAction({ type: 'open_url', url: 'file:///c:/Windows/System32' }), PlannerError)

console.log(`planner tests passed: ${cases.length} rule cases plus wake/LLM validation`)
