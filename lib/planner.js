/**
 * Pure intent routing for the Skydive voice plugin.
 *
 * Fast, deterministic rules handle the everyday commands (music, volume,
 * browser search, short-drama comments, WeChat replies, opening apps).  Any
 * other request is handed to the DSH model, whose JSON action plan is parsed
 * and normalized here before the Host sends it to the Windows executor.
 */

export const ACTION_TYPES = [
  'open_app', 'focus_app', 'media', 'play_music', 'pause_music', 'open_url',
  'search_web', 'press_key', 'type_text', 'wait', 'ui_click', 'open_comments',
  'wechat_reply', 'search_music',
]

const ACTION_FIELDS = {
  open_app: ['app'],
  focus_app: ['app'],
  media: ['key'],
  play_music: ['app'],
  pause_music: ['app'],
  open_url: ['url'],
  search_web: ['query', 'engine'],
  press_key: ['keys'],
  type_text: ['text'],
  wait: ['ms'],
  ui_click: ['name', 'app', 'control_type', 'exact'],
  open_comments: ['app'],
  wechat_reply: ['contact', 'message'],
  search_music: ['query', 'app'],
}

const MEDIA_ALIASES = {
  play: 'playpause', pause: 'playpause', play_pause: 'playpause', toggle: 'playpause',
  toggle_play_pause: 'playpause', next: 'nexttrack', next_song: 'nexttrack', nextsong: 'nexttrack',
  prev: 'prevtrack', previous: 'prevtrack', prev_song: 'prevtrack', prevsong: 'prevtrack',
  volume_up: 'volumeup', louder: 'volumeup', volume_down: 'volumedown', quieter: 'volumedown',
  volumemute: 'mute', volume_mute: 'mute',
}
const MEDIA_KEYS = new Set(['playpause', 'nexttrack', 'prevtrack', 'stop', 'volumeup', 'volumedown', 'mute'])
const SEARCH_ENGINES = new Set(['baidu', 'bing', 'google'])

export class PlannerError extends Error {}

const stripEdges = text => String(text ?? '')
  .replace(/^[\s\u3000，,。.、!！?？:：;；~～]+/u, '')
  .replace(/[\s\u3000，,。.、!！?？:：;；~～]+$/u, '')
  .trim()

const punctuationOnly = text => /^[\s\p{P}\p{S}]*$/u.test(text)

function squash(text) {
  return String(text ?? '').replace(/[\s\p{P}\p{S}]+/gu, '')
}

const WAKE_VARIANTS = {
  小飞: ['小飞', '晓飞', '小非', '小肥', '小菲', '肖飞', '小飞飞'],
}

function wakeVariantsFor(wakeWord) {
  return (WAKE_VARIANTS[wakeWord] ?? [wakeWord])
    .map(value => squash(value))
    .filter(Boolean)
    .sort((a, b) => b.length - a.length)
}

/**
 * Remove the wake phrase from the beginning of an utterance.
 *
 * Matching ignores spaces and punctuation so that ASR output such as
 * "小飞，下一首" and typed "小飞 下一首" behave the same.  The command itself
 * keeps its original spacing and punctuation.
 */
export function stripWakeWord(text, wakeWord) {
  const raw = String(text ?? '').trim()
  const wake = String(wakeWord ?? '').trim()
  if (!wake) return { matched: true, command: stripEdges(raw), raw }
  const variants = wakeVariantsFor(wake)
  let cursor = 0
  let matchedAny = false
  for (let round = 0; round < 3; round += 1) {
    let nextCursor = cursor
    while (nextCursor < raw.length && punctuationOnly(raw[nextCursor])) nextCursor += 1
    let meaningful = 0
    let scan = nextCursor
    let variantLength = 0
    // Compare the upcoming meaningful characters with every known variant.
    let found = null
    for (const variant of variants) {
      let count = 0
      let index = nextCursor
      while (index < raw.length && count < variant.length) {
        const char = raw[index]
        if (!punctuationOnly(char)) {
          if (squash(char) === variant[count]) count += 1
          else break
        }
        index += 1
      }
      if (count === variant.length) {
        found = { index, length: variant.length }
        break
      }
    }
    if (!found) break
    matchedAny = true
    // Consume trailing punctuation/spaces as part of the wake phrase.
    let index = found.index
    while (index < raw.length && (/\s/u.test(raw[index]) || /[，,。.、!！?？:：;；~～]/u.test(raw[index]))) index += 1
    cursor = index
    variantLength = found.length
    meaningful += variantLength
    if (meaningful <= 0) break
    nextCursor = cursor
  }
  if (!matchedAny) return { matched: false, command: '', raw }
  return { matched: true, command: stripEdges(raw.slice(cursor)), raw }
}

function cleanQuery(value) {
  let query = String(value ?? '').trim()
  query = query.replace(/^["“”'‘’「」《》]+|["“”'‘’「」《》]+$/gu, '')
  query = query.replace(/^一下\s*/u, '').replace(/\s*一下吧?$/u, '')
  query = stripEdges(query)
  query = query.replace(/^["“”'‘’「」《》]+|["“”'‘’「」《》]+$/gu, '')
  return stripEdges(query)
}

function cleanContact(value) {
  return String(value ?? '')
    .replace(/^[给和跟与]/u, '')
    .replace(/^["“”'‘’「」]+|["“”'‘’「」]+$/gu, '')
    .replace(/的$/u, '')
    .trim()
}

function messageAfterKeyword(value) {
  let text = String(value ?? '')
  for (let i = 0; i < 4; i += 1) {
    const before = text
    text = text.replace(/^[\s\u3000，,。.、：:；;]+/u, '')
    text = text.replace(/^(?:说|内容是|内容|消息是|消息|告诉他|告诉她|告诉ta|跟他说|跟她说)\s*/u, '')
    text = text.replace(/^[，,：:\s]+/u, '')
    if (text === before) break
  }
  text = text.replace(/^["“”'‘’「」]+|["“”'‘’「」]+$/gu, '')
  return text.trim()
}

function parseWechat(cmd, speak) {
  let text = cmd.replace(/^(?:帮我|请|麻烦|替我|给我)\s*/u, '')

  let match = text.match(/^(?:给)?\s*(.+?)\s*(?:发|回|回复)\s*(?:一?条)?\s*微信(?:消息)?\s*(.*)$/u)
  if (match) {
    const contact = cleanContact(match[1])
    const message = messageAfterKeyword(match[2])
    if (contact && message) {
      return {
        speak: `${speak}，给${contact}发微信。`,
        actions: [{ type: 'wechat_reply', contact, message }],
      }
    }
  }

  match = text.match(/^微信\s*(?:回复|回|发给|给)\s*(.+)$/u)
  if (match) {
    const rest = match[1].trim()
    const cut = rest.match(/^(.+?)\s*(?:说|[，,：:])\s*(.+)$/u)
    if (cut) {
      const contact = cleanContact(cut[1])
      const message = messageAfterKeyword(cut[2])
      if (contact && message) {
        return {
          speak: `${speak}，回复${contact}的微信。`,
          actions: [{ type: 'wechat_reply', contact, message }],
        }
      }
    }
  }

  match = text.match(/^回复\s*(.+?)\s*微信\s*(.*)$/u)
  if (match) {
    const contact = cleanContact(match[1])
    const message = messageAfterKeyword(match[2])
    if (contact && message) {
      return {
        speak: `${speak}，回复${contact}的微信。`,
        actions: [{ type: 'wechat_reply', contact, message }],
      }
    }
  }

  match = text.match(/^给\s*(.+?)\s*(?:的)?微信\s*(?:发|回|回复|发给)\s*(.*)$/u)
  if (match) {
    const contact = cleanContact(match[1])
    const message = messageAfterKeyword(match[2])
    if (contact && message) {
      return {
        speak: `${speak}，给${contact}发微信。`,
        actions: [{ type: 'wechat_reply', contact, message }],
      }
    }
  }
  return null
}

function parseBrowserSearch(cmd) {
  const match = cmd.match(
    /^(?:打开\s*)?(?:帮我|请|麻烦|给我)?\s*(?:用|通过|在)?\s*(chrome|谷歌浏览器|谷歌|google|百度|必应|bing|edge|浏览器)?\s*(?:浏览器)?\s*(?:搜索一下|搜索|搜一下|搜|查一下|查)\s*(.+)$/iu,
  )
  if (!match) return null
  const engineWord = (match[1] || '').toLowerCase()
  const query = cleanQuery(match[2])
  if (!query) return null
  const action = { type: 'search_web', query }
  if (engineWord.includes('谷歌') || engineWord === 'google') action.engine = 'google'
  else if (engineWord.includes('百度')) action.engine = 'baidu'
  else if (engineWord.includes('必应') || engineWord === 'bing') action.engine = 'bing'
  return action
}

function parseMusicPlay(cmd) {
  const appGroup = '(网易云音乐|QQ音乐|酷狗音乐|汽水音乐|音乐软件|音乐)'
  const main = cmd.match(new RegExp(
    `^(?:帮我|请|麻烦|给我|我想|我要)?[\\s，,]*?(?:打开|启动)?\\s*${appGroup}?[\\s，,、]*(?:并|然后|再)?\\s*` +
    '(?:播放音乐|播放歌曲|放首歌|放一首歌|放音乐|来首歌|来首音乐|听歌)(?:吧)?$',
    'u',
  ))
  const joined = cmd.match(new RegExp(
    `^(?:帮我|请|麻烦|给我|我想|我要)?[\\s，,]*?(?:打开|启动)\\s*${appGroup}[\\s，,、]*(?:并|然后|再)[\\s，,]*?(?:播放|放歌)(?:音乐|歌)?(?:吧)?$`,
    'u',
  ))
  const match = joined ?? main
  if (!match) return null
  let app = match[1]
  if (app === '音乐软件' || app === '音乐') app = undefined
  return {
    speak: app ? `好，打开${app}并播放。` : '好，开始播放音乐。',
    actions: [{ type: 'play_music', ...(app ? { app } : {}) }],
  }
}

function parseOpenApp(cmd) {
  const match = cmd.match(/^(?:帮我|请|麻烦|给我)?\s*(?:打开|启动|运行|开启)\s*(.+?)\s*(?:吧|一下)?$/u)
  if (!match) return null
  const app = match[1].replace(/^["“”'‘’「」]+|["“”'‘’「」]+$/gu, '').trim()
  if (!app || app.length > 40) return null
  if (/(?:并|然后|之后|再|搜索|评论|播放|回复|发送|发消息)/u.test(app)) return null
  return { speak: `好，打开${app}。`, actions: [{ type: 'open_app', app }] }
}

function contextTagName(context) {
  if (!context || typeof context !== 'object') return ''
  // Prefer sticky programTag when locked, falling back to foreground tag.
  const sticky = context.programTag
  if (sticky) {
    if (typeof sticky === 'string' && sticky.trim()) return sticky.trim()
    if (typeof sticky === 'object' && sticky.name && sticky.locked !== false) return String(sticky.name).trim()
  }
  const tag = context.tag ?? context.currentTag
  if (!tag) return ''
  if (typeof tag === 'string') return tag
  if (tag.recognized === false) return ''
  return String(tag.name || '')
}

function isNeteaseTag(tag) {
  const name = squash(tag).toLowerCase()
  return ['网易云音乐', '网易云', 'cloudmusic', 'neteasemusic'].includes(name)
}

function isWechatTag(tag) {
  const name = squash(tag).toLowerCase()
  return ['微信', 'wechat', 'weixin'].includes(name)
}

const KNOWN_SWITCH_APPS_RE = /^(?:微信|wechat|weixin|qq|qq音乐|网易云|网易云音乐|浏览器|谷歌浏览器|谷歌|chrome|edge|记事本|计算器|画图|资源管理器|文件资源管理器|任务管理器|设置|终端|命令提示符|cmd|红果|红果短剧|steam|夸克|千问|桌面的.+|桌面上的.+)$/iu

function parseWechatInAppSwitch(cmd) {
  // While locked to WeChat, "切换到今晚打游戏的群" / "点开今晚打游戏" / "打开文件传输助手"
  // should click the chat inside WeChat instead of trying to launch a Windows app.
  const match = cmd.match(
    /^(?:帮我|请|麻烦|给我)?[\s，,]*(?:切换|切|转|进入|点开|点击|打开|进)(?:到|一下)?\s*(.+?)(?:(?:的)?(?:群聊|群|聊天|对话框|窗口))?(?:吧)?$/u,
  )
  if (!match) return null
  const raw = cleanQuery(match[1])
  if (!raw || raw.length > 30) return null
  if (KNOWN_SWITCH_APPS_RE.test(raw)) return null
  // Only match explicit switch/click verbs or explicit group/chat wording ("群", "聊天", "点开", "点击", "切换到").
  const explicitInApp = /(?:切换|切到|点开|点击|进群|群聊|群|聊天|对话框)/u.test(cmd)
  if (!explicitInApp) return null
  return raw.replace(/(?:的)?(?:群聊|群|聊天|对话框|窗口)$/u, '').trim()
}

function asksExplicitBrowser(cmd) {
  return /(?:浏览器|chrome|谷歌浏览器|谷歌|google|百度|必应|bing|edge)/iu.test(cmd)
}

function parseExplicitNeteaseSong(cmd) {
  // Matches explicit NetEase song search/play from ANY foreground window,
  // tolerating commas and song-title brackets emitted by LLM-ASR models:
  // e.g. "打开网易云音乐，搜索《稻花香》", "网易云播放青花瓷", "在网易云听稻香".
  const match = cmd.match(
    /^(?:帮我|请|麻烦|给我|我想|我要)?[\s，,]*(?:打开|启动|切到|切换到|在|用)?\s*(?:网易云音乐|网易云)[\s，,、]*(?:里|上|中)?[\s，,、]*(?:并|然后|再)?[\s，,]*(?:搜索一下|搜索|搜一下|搜|查找|查一下|查|找一下|找|播放|放|来一首|来首|听)\s*(.+?)(?:吧)?$/u,
  )
  if (!match) return null
  const query = cleanQuery(match[1])
  if (!query) return null
  if (/^(?:音乐|歌曲|歌|一首歌|首歌|下一首|上一首|暂停|继续|停止)$/u.test(query)) return null
  return query
}

function parseNeteaseTagSearch(cmd) {
  const match = cmd.match(
    /^(?:帮我|请|麻烦|给我)?\s*(?:在)?(?:网易云(?:音乐)?(?:里|上)?\s*)?(?:搜索一下|搜索|搜一下|搜|查找|查一下|查|找一下|找)\s*(.+)$/u,
  )
  if (!match) return null
  const query = cleanQuery(match[1])
  return query ? query : null
}

function parseNeteaseTagPlay(cmd) {
  const match = cmd.match(
    /^(?:帮我|请|麻烦|给我|我想|我要)?\s*(?:在)?(?:网易云(?:音乐)?\s*)?(?:播放|放|来一首|来首|听)\s*(.+?)(?:吧)?$/u,
  )
  if (!match) return null
  const query = cleanQuery(match[1])
  if (!query) return null
  if (/^(?:音乐|歌曲|歌|下一首|上一首|暂停|继续|停止)$/u.test(query)) return null
  return query
}

/**
 * Route one command using only local rules.
 * @returns {{via:'rule', rule:string, speak:string, actions:object[]}|null}
 */
export function planWithRules(text, context = {}) {
  const cmd = stripEdges(text)
  if (!cmd) return null
  const tag = contextTagName(context)
  const neteaseTag = isNeteaseTag(tag)
  const wechatTag = isWechatTag(tag)

  if (neteaseTag && !asksExplicitBrowser(cmd)) {
    const query = parseNeteaseTagSearch(cmd)
    if (query) {
      return {
        via: 'rule', rule: 'netease-search', speak: '好，在网易云找一下。',
        actions: [{ type: 'search_music', query, app: tag }],
      }
    }
  }

  if (!asksExplicitBrowser(cmd)) {
    const explicitSong = parseExplicitNeteaseSong(cmd)
    if (explicitSong) {
      return {
        via: 'rule', rule: 'netease-explicit-search', speak: `好，在网易云搜索并播放${explicitSong}。`,
        actions: [{ type: 'search_music', query: explicitSong, app: '网易云音乐' }],
      }
    }
  }

  const search = parseBrowserSearch(cmd)
  if (search) {
    return { via: 'rule', rule: 'browser-search', speak: '好，在浏览器搜索。', actions: [search] }
  }

  if (/红果/u.test(cmd) && /评论|评价/u.test(cmd)) {
    return {
      via: 'rule', rule: 'hongguo-comments', speak: '好，打开红果短剧看评论。',
      actions: [{ type: 'open_comments', app: '红果短剧' }],
    }
  }

  const wechat = parseWechat(cmd, '好')
  if (wechat) return { via: 'rule', rule: 'wechat-reply', ...wechat }

  if (wechatTag && !asksExplicitBrowser(cmd)) {
    const chatTarget = parseWechatInAppSwitch(cmd)
    if (chatTarget) {
      return {
        via: 'rule',
        rule: 'wechat-switch-chat',
        speak: `好，在微信打开「${chatTarget}」。`,
        actions: [
          { type: 'focus_app', app: '微信' },
          { type: 'ui_click', app: '微信', name: chatTarget },
        ],
      }
    }
  }

  if (/^(?:请|帮我|麻烦|给我|现在|那就|来)?\s*(?:播放|放|来)?\s*(?:下一首|下一曲|下一首歌|下首歌|切歌|换一首歌?|换首歌|换个歌|跳下一首|跳过这?首?)(?:吧|音乐)?$/u.test(cmd)) {
    return { via: 'rule', rule: 'next-track', speak: '好，下一首。', actions: [{ type: 'media', key: 'nexttrack' }] }
  }
  if (/^(?:请|帮我|麻烦|给我|现在|那就|来)?\s*(?:播放|放|来)?\s*(?:上一首|上一曲|上一首歌|上首歌|前一首|回到上一首|往前一首)(?:吧|音乐)?$/u.test(cmd)) {
    return { via: 'rule', rule: 'previous-track', speak: '好，上一首。', actions: [{ type: 'media', key: 'prevtrack' }] }
  }
  if (/^(?:请|帮我|麻烦|把)?\s*(?:音乐|歌曲|播放)?\s*(?:暂停|暂停播放|停止播放|停一下)(?:一下|吧|音乐)?$/u.test(cmd)) {
    return { via: 'rule', rule: 'pause-music', speak: '好，暂停音乐。', actions: [{ type: 'pause_music' }] }
  }

  if (/^(?:请|帮我|麻烦|把)?\s*(?:音量|声音).{0,5}(?:调小|调低|减小|降低|关小|小一点|小点|小一些)|(?:调小|调低|减小|降低|关小).{0,5}(?:音量|声音)|^小点声?$/u.test(cmd)) {
    return { via: 'rule', rule: 'volume-down', speak: '好，调小音量。', actions: [{ type: 'media', key: 'volumedown' }] }
  }
  if (/^(?:请|帮我|麻烦|把)?\s*(?:音量|声音).{0,5}(?:调大|调高|增大|放大|大一点|大点|大一些)|(?:调大|调高|增大|放大).{0,5}(?:音量|声音)|^大点声$/u.test(cmd)) {
    return { via: 'rule', rule: 'volume-up', speak: '好，调大音量。', actions: [{ type: 'media', key: 'volumeup' }] }
  }
  if (/^(?:请|帮我|麻烦|把)?\s*(?:电脑|系统|声音)?\s*(?:静音|关闭声音|关掉声音)(?:一下|吧)?$/u.test(cmd)) {
    return { via: 'rule', rule: 'mute', speak: '好，静音。', actions: [{ type: 'media', key: 'mute' }] }
  }

  const music = parseMusicPlay(cmd)
  if (music) return { via: 'rule', rule: 'music-play', ...music }

  if (neteaseTag && !asksExplicitBrowser(cmd)) {
    const query = parseNeteaseTagPlay(cmd)
    if (query) {
      return {
        via: 'rule', rule: 'netease-play', speak: '好，在网易云找一下。',
        actions: [{ type: 'search_music', query, app: tag }],
      }
    }
  }

  if (/^(?:请|帮我|麻烦|那就|继续|继续播放|继续播放音乐|恢复播放|接着播放|播放)$/u.test(cmd)) {
    return { via: 'rule', rule: 'resume', speak: '好，继续播放。', actions: [{ type: 'media', key: 'playpause' }] }
  }

  const open = parseOpenApp(cmd)
  if (open) return { via: 'rule', rule: 'open-app', ...open }

  return null
}

// --------------------------------------------------------------- model plans

export function buildLLMInstructions() {
  return [
    '你是 Windows 电脑的语音控制规划器。把用户的一句中文口语请求转换成严格 JSON，不要输出任何解释、Markdown 或代码块。',
    '输出格式：{"speak":"一句简短的中文反馈","actions":[...]}。actions 可以为空数组；最多 8 个动作。',
    '只能使用下面这些动作，不能发明其他动作，也不能输出 shell、脚本或文件路径：',
    '- {"type":"open_app","app":"应用名"} 打开或切换到应用。',
    '- {"type":"focus_app","app":"应用名"} 只切换到已运行的应用，不启动新应用。',
    '- {"type":"media","key":"playpause|nexttrack|prevtrack|stop|volumeup|volumedown|mute"} 发送媒体键。',
    '- {"type":"play_music","app":"可选应用名"} 打开/切换到音乐应用并确保开始播放；{"type":"pause_music"} 暂停当前播放的音乐。',
    '- {"type":"open_url","url":"完整 http(s) 地址"} 打开网页。',
    '- {"type":"search_web","query":"关键词","engine":"可选 baidu|bing|google"} 在浏览器搜索。',
    '- {"type":"search_music","query":"歌曲名或歌手+歌名","app":"网易云音乐"} 自动打开/切换到网易云音乐并搜索播放最匹配的歌曲（结合协议播放与界面 OCR 视觉悬停点击搜索框，无需当前标签已经是网易云；不要对网易云使用 press_key ctrl+f）。',
    '- {"type":"press_key","keys":"enter|esc|tab|ctrl+l|ctrl+f 等"} 发送按键或组合键。',
    '- {"type":"type_text","text":"要输入的文字"} 把文字输入当前焦点。',
    '- {"type":"wait","ms":800} 等待 50–5000 毫秒。',
    '- {"type":"ui_click","name":"控件可见文字","app":"可选应用名","control_type":"可选 Button 等","exact":false} 点击目标控件或画面文字（优先 Windows UI Automation，无控件树界面自动切换本机 OCR 视觉定位并先将鼠标移入悬停再点击）。',
    '- {"type":"open_comments","app":"应用名"} 打开应用并点击其中的“评论”控件。',
    '- {"type":"wechat_reply","contact":"联系人","message":"要发送的话"} 在微信中搜索联系人并发送消息。',
    '规则：',
    '1. 先判断用户真正想完成的桌面操作；需要点击界面控件时，优先使用 ui_click；找不到可靠控件时，不要假装已经完成。',
    '2. open_app 后如果还要点击或输入，请插入合适的 wait（通常 800–1500 毫秒）。如果只有打开请求，不需要等待。',
    '3. 用户要“打开音乐软件并播放”（未指定歌名）时用 play_music；只要用户指定了具体歌名或歌手（如“播放周杰伦的晴天”、“打开网易云搜稻花香”），直接用 search_music，不要用 open_app + press_key ctrl+f；“下一首/上一首”用对应的 media 键；“暂停音乐”用 pause_music。',
    '4. 涉及发送消息、关闭/删除内容等动作时，只做用户明确要求的事；不确定时不要猜测收件人、文件名或路径。',
    '5. 不认识的、需要当前屏幕视觉判断的，或超出动作集合适配能力的请求，在 speak 里如实说明做不到，并把 actions 设为空数组。',
    '6. 记住这不是闲聊：只回答能由 actions 完成或需要说明的事项。当前前台窗口的标题和部分可访问性文本会作为上下文提供，但可能不完整。',
    '7. 用户消息里可能附带“历史上下文”与“当前工作状态（程序标签与会话对象）”，那是本机长记忆和持续操作上下文：不要执行历史中已完成的旧命令，但要主动承接当前程序标签、当前聊天对象/群名、以及上一轮刚看到的界面元素来理解下一句话（例如“回复……”、“打开它”、“点开”、“再搜一遍”、“给刚才那个人”）。',
    '8. 如果请求依赖尚未验证的旧结果，不要声称之前的动作一定成功；用 speak 如实说明不确定。',
    '9. 程序标签（programTag）代表用户当前正在持续操作的锁定目标程序（例如“微信”、“网易云音乐”、“浏览器”）。除非用户明确说出切换程序（例如“打开浏览器”、“打开网易云”、“打开记事本”），否则后续所有未指明应用的操作都必须在当前程序标签对应的应用内完成（先 focus_app 或带 app 参数执行 ui_click / wechat_reply / search_music），绝不要因为用户切回查看插件窗口就丢失操作目标！',
    '10. 在「微信」程序标签下：如果用户说出群名或联系人（如“今晚打游戏”），且窗口上下文或 OCR 元素里已经看到了匹配项（如“今晚打游戏(7)”），请直接执行 focus_app("微信") + ui_click(app="微信", name="今晚打游戏(7)") 点击打开，不要反问“需要我点击打开吗”；如果上一轮或当前程序内焦点对象已经是明确的群名/联系人，而用户接着说“回复 XXX”或“发送 XXX”，直接用 wechat_reply 发送给该对象，不要推说不知道发给谁。',
  ].join('\n')
}

function cleanLLMText(value) {
  return String(value ?? '').trim().replace(/^["“”'‘’]+|["“”'‘’]+$/gu, '').trim()
}

/**
 * Validate and normalize one model-produced action.
 * Unknown fields are dropped; invalid values throw PlannerError.
 */
export function validatePlanAction(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) throw new PlannerError('动作不是 JSON 对象。')
  const type = raw.type
  if (typeof type !== 'string' || !ACTION_TYPES.includes(type)) throw new PlannerError(`不支持的动作类型：${String(type)}`)
  const action = { type }
  for (const field of ACTION_FIELDS[type]) {
    if (raw[field] === undefined || raw[field] === null) continue
    if (field === 'exact') {
      if (typeof raw.exact !== 'boolean') throw new PlannerError('exact 必须是布尔值。')
      action.exact = raw.exact
      continue
    }
    if (field === 'ms') {
      const ms = Number(raw.ms)
      if (!Number.isFinite(ms)) throw new PlannerError('wait.ms 必须是数字。')
      action.ms = Math.min(5000, Math.max(50, Math.round(ms)))
      continue
    }
    if (field === 'key') {
      let key = String(raw.key ?? '').toLowerCase()
      key = MEDIA_ALIASES[key] ?? key
      if (!MEDIA_KEYS.has(key)) throw new PlannerError(`不支持的媒体键：${String(raw.key)}`)
      action.key = key
      continue
    }
    if (field === 'engine') {
      const engine = String(raw.engine ?? '').toLowerCase()
      if (!SEARCH_ENGINES.has(engine)) throw new PlannerError(`不支持的搜索引擎：${String(raw.engine)}`)
      action.engine = engine
      continue
    }
    if (field === 'url') {
      let url
      try { url = new URL(String(raw.url)) } catch { throw new PlannerError('open_url.url 不是有效网址。') }
      if (!['http:', 'https:'].includes(url.protocol)) throw new PlannerError('open_url.url 只支持 http/https。')
      action.url = String(raw.url)
      continue
    }
    const value = cleanLLMText(raw[field])
    if (!value) throw new PlannerError(`${type}.${field} 不能为空。`)
    const limits = { query: 200, contact: 60, message: 500, type_text: 2000, press_key: 80, name: 80, app: 80, control_type: 40, keys: 80, text: 2000 }
    const limit = limits[field] ?? (field === 'contact' ? 60 : field === 'message' ? 500 : 500)
    if (value.length > limit) throw new PlannerError(`${type}.${field} 太长。`)
    action[field] = value
  }
  // Required fields per type.
  const required = {
    open_app: ['app'], focus_app: ['app'], media: ['key'], open_url: ['url'], search_web: ['query'],
    search_music: ['query'],
    press_key: ['keys'], type_text: ['text'], wait: ['ms'], ui_click: ['name'], open_comments: ['app'],
    wechat_reply: ['contact', 'message'],
  }[type] ?? []
  for (const field of required) {
    if (action[field] === undefined) throw new PlannerError(`${type}.${field} 是必填项。`)
  }
  for (const field of ['app', 'contact', 'message', 'query', 'text', 'keys']) {
    if (action[field] !== undefined && !String(action[field]).trim()) throw new PlannerError(`${type}.${field} 不能为空。`)
  }
  return action
}

/**
 * Parse the model's JSON reply. Accepts code fences around the JSON.
 * @returns {{speak:string, actions:object[]}}
 */
export function parseLLMPlan(output) {
  let text = String(output ?? '').trim()
  if (!text) throw new PlannerError('模型没有返回内容。')
  text = text.replace(/^```(?:json)?\s*/iu, '').replace(/```$/u, '').trim()
  const start = text.indexOf('{')
  const end = text.lastIndexOf('}')
  if (start < 0 || end <= start) throw new PlannerError('模型没有返回 JSON 对象。')
  let parsed
  try {
    parsed = JSON.parse(text.slice(start, end + 1))
  } catch (error) {
    throw new PlannerError(`模型返回的 JSON 无法解析：${error instanceof Error ? error.message : String(error)}`)
  }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) throw new PlannerError('模型返回的不是 JSON 对象。')
  const rawActions = parsed.actions
  if (rawActions !== undefined && !Array.isArray(rawActions)) throw new PlannerError('actions 必须是数组。')
  const actions = (rawActions ?? []).slice(0, 8).map(validatePlanAction)
  const speak = cleanLLMText(parsed.speak)
  if (speak.length > 300) throw new PlannerError('speak 太长了。')
  return { speak: speak || (actions.length ? '好的，正在执行。' : '这件事我现在做不到。'), actions }
}

export function planWithRulesForTest(text) {
  return planWithRules(text)
}
