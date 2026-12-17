/**
 * Pure long-term memory logic for the Skydive voice plugin.
 *
 * The Host owns persistence (memory.json) and side effects.  This module only
 * parses explicit memory directives, resolves context-dependent follow-ups
 * against prior turns, and selects compact memory context for the DSH model.
 *
 * Memory is local data first: local rules can resolve "刚才那个人", "再搜
 * 一遍", "再来一次" etc. without a model call.  When a request still needs the
 * model, relevant prior turns and remembered facts are supplied as data.
 */

const SAFE_REPEAT_TYPES = new Set([
  'open_app', 'focus_app', 'media', 'play_music', 'pause_music',
  'open_url', 'search_web', 'wait', 'open_comments',
])

const FACT_QUERY_PATTERNS = [
  /^(?:你|我)?(?:都)?记住了?(?:些)?(?:什么|啥|哪些)(?:东西|内容)?(?:了)?[？?吗]?$/u,
  /^我(?:刚才|之前|昨天|今天|上次)?(?:让|叫)你记住了?(?:什么|啥|哪些)[？?吗]?$/u,
  /^(?:你|我)?(?:的)?(?:偏好|喜好)(?:是什么|有哪些|是啥|有什么)?[？?吗]?$/u,
  /^你(?:还)?记得(?:我|我的)(?:什么|哪些|什么偏好|哪些偏好)[？?吗]?$/u,
  /^你(?:还)?记得(?:我|我的)?(?:喜欢|偏好|喜好)(?:什么|啥|哪些)[？?吗]?$/u,
  /^你(?:都)?记得(?:些)?(?:什么|啥|哪些)(?:东西|内容)?[？?吗]?$/u,
  /^你(?:都)?知道(?:我|我的)(?:什么|哪些)[？?吗]?$/u,
]

const HISTORY_QUERY_PATTERNS = [
  /^(?:我)?(?:(今天|昨天|刚才|刚刚|之前|上次))?(?:让|叫)你(?:做|干|执行)了(?:什么|啥|哪些)(?:事|事情)?[？?吗]?$/u,
  /^你(?:(今天|昨天|刚才|刚刚|之前|上次))?(?:都)?(?:做|干|执行)了(?:什么|啥|哪些)(?:事|事情)?[？?吗]?$/u,
  /^你(?:(今天|昨天|刚才|刚刚|之前|上次))?让我(?:做|干|执行)了(?:什么|啥|哪些)(?:事|事情)?[？?吗]?$/u,
  /^(?:(今天|昨天|刚才|刚刚|之前|上次))?(?:都)?(?:做|干|执行)了(?:什么|啥|哪些)(?:事|事情)?[？?吗]?$/u,
]

const PRONOUN_RE = /(?:刚才|刚刚|上次)(?:那个|那位|的)?(?:人|联系人|朋友)/u
const AMBIGUOUS_CONTACT_RE = /^(?:(?:刚才|刚刚|上次)(?:那个|那位|的)?(?:人|联系人|朋友)?|他|她|它|他们|她们|对方|某人|那个人|这个人|那位|这位|那个|这个)$/u

const SEARCH_REPEAT_PATTERNS = [
  /^(?:那就|请|帮我|麻烦)?\s*(?:再|重新)\s*(?:搜索|搜|查)(?:一下|一遍|一次)?(?:吧)?$/u,
  /^(?:请|帮我|麻烦)?\s*(?:搜索|搜|查)(?:一下)?\s*(?:刚才|刚刚|上次)(?:那个|的)(?:内容|东西)?(?:吧)?$/u,
  /^(?:请|帮我|麻烦)?\s*(?:把)?(?:刚才|刚刚|上次)(?:那个|的)(?:再)?(?:搜索|搜|查)(?:一下|一遍)?(?:吧)?$/u,
]

const LAST_APP_PATTERNS = [
  /^(?:请|帮我|麻烦)?\s*(?:再)?\s*(?:打开|启动|运行)\s*(?:刚才|刚刚|上次)(?:那个|的|用过的)?\s*(?:应用|软件|程序|app|窗口|东西)?\s*(?:吧)?$/iu,
  /^(?:请|帮我|麻烦)?\s*(?:把)?(?:刚才|刚刚|上次)(?:那个|的)?\s*(?:应用|软件|程序|app|窗口)\s*(?:再)?(?:打开|启动|运行)(?:一下|吧)?$/iu,
]

const LAST_URL_PATTERNS = [
  /^(?:请|帮我|麻烦)?\s*(?:再)?\s*(?:打开|访问)\s*(?:刚才|刚刚|上次)(?:那个|的)?\s*(?:网页|网址|链接|页面)\s*(?:吧)?$/iu,
  /^(?:请|帮我|麻烦)?\s*(?:把)?(?:刚才|刚刚|上次)(?:那个|的)?\s*(?:网页|网址|链接|页面)\s*(?:再)?(?:打开|访问)(?:一下|吧)?$/iu,
]

const VOLUME_DOWN_PATTERNS = [
  /^(?:再|把)?\s*(?:把)?\s*(?:声音|音量)?\s*(?:调)?\s*(?:小|低|轻)\s*(?:一)?点(?:儿)?(?:吧)?$/u,
  /^(?:再|把)?\s*(?:把)?\s*(?:声音|音量)?\s*(?:调)?\s*(?:小点声|小声点|小声一点|轻点)(?:吧)?$/u,
]

const VOLUME_UP_PATTERNS = [
  /^(?:再|把)?\s*(?:把)?\s*(?:声音|音量)?\s*(?:调)?\s*(?:大|高|响)\s*(?:一)?点(?:儿)?(?:吧)?$/u,
  /^(?:再|把)?\s*(?:把)?\s*(?:声音|音量)?\s*(?:调)?\s*(?:大点声|大声点|大声一点)(?:吧)?$/u,
]

const REPEAT_PATTERNS = [
  /^(?:那就|请|帮我|麻烦)?\s*(?:再来一次|再来一遍|再做一次|再做一遍|再执行一次|重复(?:一下)?(?:刚才|上一条|上一次)?的?(?:命令|指令|操作)?|重复一次|照刚才(?:的)?再(?:做|来)一次|继续刚才(?:的)?|同上)(?:吧)?$/u,
]

const FORGET_ALL_RE = /^(?:请|帮我|麻烦)?\s*(?:清空|清除|删除|删掉|忘掉)(?:所有|全部)?\s*(?:我的|现有的|本地的)?\s*(?:的)?\s*(?:长)?记忆(?:吧)?[。.!！]?$/u
const REMEMBER_RE = /^(?:请|你|麻烦)?\s*(?:帮我)?\s*(?:记住|记一下|记下)(?:一下)?(?:[：:，,]\s*|\s+)?(.+)$/u
const FORGET_ONE_RE = /^(?:请|你|麻烦)?\s*(?:帮我)?\s*(?:忘掉|忘记|删掉)(?:一下)?(?:[：:，,]\s*|\s+)?(.+)$/u
const FORGET_PUT_RE = /^(?:请|你|麻烦)?\s*(?:帮我)?\s*把(.+?)(?:忘掉|忘记|删掉)(?:一下|吧)?$/u

const FULL_WIDTH_TRAILING = /[。.!！?？]+$/u

function trimCommand(text) {
  return String(text ?? '').trim().replace(FULL_WIDTH_TRAILING, '').trim()
}

function cleanSpokenText(text) {
  return String(text ?? '')
    .trim()
    .replace(/^["“”'‘’「」]+|["“”'‘’「」]+$/gu, '')
    .trim()
}

function scopeFromWord(word) {
  if (word === '今天') return 'today'
  if (word === '昨天') return 'yesterday'
  return 'recent'
}

/**
 * Parse one explicit voice/typed memory directive.
 * @returns {{kind:'remember',text:string}|{kind:'forget',text:string}|{kind:'forgetAll'}|{kind:'listFacts'}|{kind:'listHistory',scope:'recent'|'today'|'yesterday'}|null}
 */
export function parseMemoryDirective(raw) {
  const text = trimCommand(raw)
  if (!text) return null
  if (FORGET_ALL_RE.test(text)) return { kind: 'forgetAll' }
  if (FACT_QUERY_PATTERNS.some(pattern => pattern.test(text))) return { kind: 'listFacts' }
  for (const pattern of HISTORY_QUERY_PATTERNS) {
    const match = text.match(pattern)
    if (match) return { kind: 'listHistory', scope: scopeFromWord(match[1]) }
  }
  const forgetPut = text.match(FORGET_PUT_RE)
  if (forgetPut) {
    const target = cleanSpokenText(forgetPut[1])
    if (target) return { kind: 'forget', text: target }
  }
  const forget = text.match(FORGET_ONE_RE)
  if (forget) {
    const target = cleanSpokenText(forget[1])
    if (target) return { kind: 'forget', text: target }
  }
  const remember = text.match(REMEMBER_RE)
  if (remember) {
    const fact = cleanSpokenText(remember[1])
    if (fact) return { kind: 'remember', text: fact }
  }
  return null
}

/** Whether the executed actions of a turn may be repeated automatically. */
export function safeToRepeat(actions) {
  if (!Array.isArray(actions) || actions.length === 0) return true
  return actions.every(action => action && typeof action === 'object' && SAFE_REPEAT_TYPES.has(action.type))
}

/** A WeChat contact that still needs the user to say an actual name. */
export function isAmbiguousWechatContact(contact) {
  const value = String(contact ?? '').trim()
  return /^(?:刚才|刚刚|上次)/u.test(value) || AMBIGUOUS_CONTACT_RE.test(value)
}

function allActions(turns) {
  const actionGroups = []
  for (let i = turns.length - 1; i >= 0; i -= 1) {
    const actions = Array.isArray(turns[i].actions) ? turns[i].actions : []
    for (let j = actions.length - 1; j >= 0; j -= 1) actionGroups.push(actions[j])
  }
  return actionGroups
}

function findLatestAction(turns, types, field) {
  for (const action of allActions(turns)) {
    if (!action || !types.includes(action.type)) continue
    if (field && (typeof action[field] !== 'string' || !action[field])) continue
    return action
  }
  return null
}

/**
 * Resolve a context-dependent follow-up using prior turns.
 * @param {string} raw current request text (without wake word)
 * @param {{turns?: object[]}} memory
 * @returns {{type:'rewrite', text:string, memoryUsed:true, reason:string}|{type:'plan', plan:{speak:string, actions:object[]}, planSource:'memory', memoryUsed:true, reason:string}|{type:'reply', speak:string, planSource:'memory', memoryUsed:true, reason:string}|null}
 */
export function resolveMemoryUse(raw, memory) {
  const text = trimCommand(raw)
  const turns = Array.isArray(memory?.turns) ? memory.turns : []
  if (!text || !turns.length) return null
  const latestTurn = turns[turns.length - 1]

  if (/微信/u.test(text) && PRONOUN_RE.test(text)) {
    const contact = findLatestAction(turns, ['wechat_reply'], 'contact')?.contact
    if (contact) {
      return {
        type: 'rewrite',
        text: text.replace(new RegExp(PRONOUN_RE.source, 'gu'), () => contact),
        memoryUsed: true,
        reason: 'wechat-contact',
      }
    }
  }

  if (SEARCH_REPEAT_PATTERNS.some(pattern => pattern.test(text))) {
    const action = findLatestAction(turns, ['search_web'], 'query')
    if (action) {
      const next = { type: 'search_web', query: action.query }
      if (action.engine) next.engine = action.engine
      return {
        type: 'plan',
        plan: { speak: '好，再搜索一次。', actions: [next] },
        planSource: 'memory',
        memoryUsed: true,
        reason: 'search-repeat',
      }
    }
  }

  if (LAST_APP_PATTERNS.some(pattern => pattern.test(text))) {
    const action = findLatestAction(turns, ['open_app', 'focus_app'], 'app')
    if (action) {
      return {
        type: 'plan',
        plan: { speak: `好，再打开${action.app}。`, actions: [{ type: 'open_app', app: action.app }] },
        planSource: 'memory',
        memoryUsed: true,
        reason: 'last-app',
      }
    }
  }

  if (LAST_URL_PATTERNS.some(pattern => pattern.test(text))) {
    const action = findLatestAction(turns, ['open_url'], 'url')
    if (action) {
      return {
        type: 'plan',
        plan: { speak: '好，再打开刚才的网页。', actions: [{ type: 'open_url', url: action.url }] },
        planSource: 'memory',
        memoryUsed: true,
        reason: 'last-url',
      }
    }
  }

  const previousVolume = latestTurn && Array.isArray(latestTurn.actions)
    ? latestTurn.actions.find(action => action && action.type === 'media'
      && (action.key === 'volumeup' || action.key === 'volumedown'))
    : null
  if (previousVolume) {
    if (VOLUME_DOWN_PATTERNS.some(pattern => pattern.test(text))) {
      return {
        type: 'plan',
        plan: { speak: '好，再调小一点。', actions: [{ type: 'media', key: 'volumedown' }] },
        planSource: 'memory', memoryUsed: true, reason: 'volume-followup',
      }
    }
    if (VOLUME_UP_PATTERNS.some(pattern => pattern.test(text))) {
      return {
        type: 'plan',
        plan: { speak: '好，再调大一点。', actions: [{ type: 'media', key: 'volumeup' }] },
        planSource: 'memory', memoryUsed: true, reason: 'volume-followup',
      }
    }
  }

  if (REPEAT_PATTERNS.some(pattern => pattern.test(text))) {
    if (!latestTurn || typeof latestTurn.text !== 'string' || !latestTurn.text) return null
    if (!safeToRepeat(latestTurn.actions)) {
      return {
        type: 'reply',
        speak: '上一条指令包含发送消息、输入文字或点击等可能重复产生副作用的操作，我不会自动重复。请把要再做一次的事情完整说一遍。',
        planSource: 'memory',
        memoryUsed: true,
        reason: 'unsafe-repeat',
      }
    }
    return { type: 'rewrite', text: latestTurn.text, memoryUsed: true, reason: 'repeat' }
  }
  return null
}

function truncate(value, max) {
  const text = String(value ?? '')
  return text.length > max ? `${text.slice(0, max - 1)}…` : text
}

function compactActionForContext(action) {
  if (!action || typeof action !== 'object') return null
  const result = { type: action.type }
  for (const [key, value] of Object.entries(action)) {
    if (key === 'type' || key === 'ok') continue
    if (typeof value === 'string') result[key] = truncate(value, 200)
    else if (typeof value === 'number' || typeof value === 'boolean') result[key] = value
  }
  return result
}

function compactTurnForContext(turn) {
  const actions = Array.isArray(turn.actions) ? turn.actions.slice(0, 6).map(compactActionForContext).filter(Boolean) : []
  return {
    at: new Date(Number(turn.ts) || 0).toISOString(),
    request: truncate(turn.text, 220),
    result: turn.ok ? '成功' : '失败',
    ...(turn.error ? { error: truncate(turn.error, 160) } : {}),
    actions,
    reply: truncate(turn.reply, 160),
  }
}

function tokenSet(value) {
  const source = String(value ?? '').toLowerCase()
  const compact = source.replace(/[^\p{L}\p{N}]+/gu, '')
  const tokens = new Set()
  for (const word of source.matchAll(/[a-z0-9]{2,}/gu)) tokens.add(word[0])
  for (let i = 0; i < compact.length - 1; i += 1) tokens.add(compact.slice(i, i + 2))
  return tokens
}

function scoreTokens(tokens, text) {
  if (!tokens.size) return 0
  const haystack = String(text ?? '').toLowerCase()
  let score = 0
  for (const token of tokens) if (haystack.includes(token)) score += 1
  return score
}

function actionText(actions) {
  if (!Array.isArray(actions)) return ''
  return actions.map(action => Object.entries(action || {})
    .filter(([key]) => key !== 'ok')
    .map(([, value]) => String(value))
    .join(' ')).join(' ')
}

/**
 * Select compact, bounded memory context for an LLM planning call.
 * @returns {{used:boolean, context:{facts:{at:string,text:string}[], recentTurns:object[], relevantTurns:object[]}|null}}
 */
export function buildLLMMemoryContext(raw, memory) {
  const command = String(raw ?? '')
  const turns = Array.isArray(memory?.turns) ? memory.turns : []
  const facts = Array.isArray(memory?.facts) ? memory.facts : []
  if (!turns.length && !facts.length) return { used: false, context: null }
  const queryTokens = tokenSet(command)
  const recentTurns = turns.slice(-6)
  const olderTurns = turns.slice(0, -6)
  const relevantTurns = olderTurns
    .map(turn => ({
      turn,
      score: scoreTokens(queryTokens, `${turn.text ?? ''} ${turn.reply ?? ''} ${actionText(turn.actions)}`),
    }))
    .filter(item => item.score > 0)
    .sort((a, b) => b.score - a.score || Number(b.turn.ts) - Number(a.turn.ts))
    .slice(0, 4)
    .map(item => item.turn)
  const selectedFacts = facts.length <= 8
    ? facts.slice(-8)
    : facts
      .map((fact, index) => ({
        fact,
        score: scoreTokens(queryTokens, fact.text),
        index,
      }))
      .sort((a, b) => b.score - a.score || Number(b.fact.ts) - Number(a.fact.ts) || b.index - a.index)
      .slice(0, 8)
      .sort((a, b) => Number(a.fact.ts) - Number(b.fact.ts))
      .map(item => item.fact)
  return {
    used: true,
    context: {
      facts: selectedFacts.map(fact => ({ at: new Date(Number(fact.ts) || 0).toISOString(), text: truncate(fact.text, 220) })),
      recentTurns: recentTurns.map(compactTurnForContext),
      relevantTurns: relevantTurns.map(compactTurnForContext),
    },
  }
}

/** Format remembered facts for a direct reply. */
export function formatFacts(facts, max = 8) {
  if (!Array.isArray(facts) || facts.length === 0) return '我还没有记住任何信息。'
  const recent = facts.slice(-max).reverse()
  return ['我记得这些：', ...recent.map((fact, index) => `${index + 1}. ${fact.text}`)].join('\n')
}

/** Format prior requests for a direct reply. */
export function formatHistory(turns, scope = 'recent', now = Date.now(), max = 8) {
  const all = Array.isArray(turns) ? turns : []
  let filtered = all
  if (scope === 'today' || scope === 'yesterday') {
    const start = new Date(now)
    start.setHours(0, 0, 0, 0)
    const today = start.getTime()
    const yesterday = new Date(start)
    yesterday.setDate(yesterday.getDate() - 1)
    filtered = scope === 'today'
      ? all.filter(turn => Number(turn.ts) >= today)
      : all.filter(turn => Number(turn.ts) >= yesterday.getTime() && Number(turn.ts) < today)
  }
  if (!filtered.length) return '没有找到对应的操作记录。'
  const lines = filtered.slice(-max).reverse().map((turn, index) => {
    const when = new Date(Number(turn.ts) || 0).toLocaleString('zh-CN', {
      month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
    })
    return `${index + 1}. ${when} ${turn.text}（${turn.ok ? '完成' : '失败'}）`
  })
  return ['操作记录：', ...lines].join('\n')
}

export const memoryInternals = {
  FACT_QUERY_PATTERNS,
  HISTORY_QUERY_PATTERNS,
  SEARCH_REPEAT_PATTERNS,
  LAST_APP_PATTERNS,
  LAST_URL_PATTERNS,
  VOLUME_DOWN_PATTERNS,
  VOLUME_UP_PATTERNS,
  REPEAT_PATTERNS,
  PRONOUN_RE,
  SAFE_REPEAT_TYPES,
  AMBIGUOUS_CONTACT_RE,
}
