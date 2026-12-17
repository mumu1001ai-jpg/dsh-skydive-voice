import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import vm from 'node:vm'

const file = join(import.meta.dirname, '..', 'client.js')
const source = readFileSync(file, 'utf8')

let loaded = null
globalThis.window = {
  __ModuleLoader__: {
    load(spec) { loaded = spec },
  },
}
vm.runInThisContext(source, { filename: file })
assert.ok(loaded, 'client module registered with the module loader')
assert.equal(loaded.id, 'dsh-skydive-voice')
assert.equal(typeof loaded.factory, 'function')

const hooks = {
  useEffect() {},
  useRef(value) { return { current: value } },
  useState(value) { return [value, () => {}] },
  useSyncExternalStore(_subscribe, getSnapshot) { return getSnapshot() },
}
const React = {
  createElement: () => null,
  useEffect: hooks.useEffect,
  useRef: hooks.useRef,
  useState: hooks.useState,
  useSyncExternalStore: hooks.useSyncExternalStore,
}
const dicts = {}
let locale = 'zh'
let currentPlugin = null
const registrations = []
const cleanups = []
const plugin = loaded.factory(name => {
  if (name === 'react') return React
  throw new Error(`unexpected require: ${name}`)
})
currentPlugin = plugin
assert.deepEqual(plugin.inject, ['slots', 'locale'])

const ctx = {
  effect(callback) {
    const dispose = callback()
    if (typeof dispose === 'function') cleanups.push(dispose)
  },
  locale: {
    bind(ns) {
      return (key, params) => {
        const dictionary = dicts[locale] ?? {}
        const template = dictionary[key]
        if (typeof template !== 'string') return key
        return template.replace(/\{(\w+)\}/g, (_, name) => params?.[name] ?? `{${name}}`)
      }
    },
    register(ns, localeId, dictionary) {
      assert.equal(ns, 'skydive')
      dicts[localeId] = dictionary
      return () => {}
    },
  },
  slots: {
    inject(_owner, callback) { return callback() },
    register(options, component) {
      registrations.push({ options, component })
      return () => {}
    },
  },
}
plugin.apply(ctx)

assert.ok(dicts.zh, 'zh dictionary registered')
assert.ok(dicts.en, 'en dictionary registered')
const zhKeys = Object.keys(dicts.zh).sort()
const enKeys = Object.keys(dicts.en).sort()
assert.deepEqual(enKeys, zhKeys, 'zh and en dictionaries have identical keys')
assert.deepEqual(registrations.map(entry => entry.options.name).sort(), ['main', 'shell.overlay', 'sidebar.panellist'])

const bySlot = Object.fromEntries(registrations.map(entry => [entry.options.name, entry.options]))
assert.equal(bySlot.main.key, 'skydive-voice')
assert.equal(bySlot['sidebar.panellist'].id, 'skydive-voice')
assert.equal(bySlot['shell.overlay'].id, 'skydive-voice')
assert.equal(bySlot['sidebar.panellist'].label(), '语音控电脑')
assert.equal(bySlot['shell.overlay'].locale, 'skydive')
assert.equal(typeof bySlot.main.inject().translate, 'function')
locale = 'en'
assert.equal(bySlot['sidebar.panellist'].label(), 'Voice control')
locale = 'zh'

const used = new Set()
for (const match of source.matchAll(/'((?:phase|service|display|asr|command|heard|history|overlay|footer|memory|nav|title|subtitle|loading|loadFailed|connectionLost)\.[A-Za-z.]+)'/g)) {
  used.add(match[1])
}
for (const key of used) {
  assert.ok(zhKeys.includes(key), `missing zh key: ${key}`)
  assert.ok(enKeys.includes(key), `missing en key: ${key}`)
}
for (const phase of ['stopped', 'starting', 'stopping', 'loading_model', 'opening_mic', 'listening', 'idle', 'mic_error', 'error', 'unknown']) {
  assert.ok(zhKeys.includes(`phase.${phase}`), `missing phase key: ${phase}`)
}
for (const status of ['queued', 'planning', 'executing', 'done', 'failed']) {
  assert.ok(zhKeys.includes(`history.${status}`), `missing history status key: ${status}`)
}

assert.equal(/#[0-9a-fA-F]{3,8}\b/.test(source), false, 'client CSS/UI uses theme tokens, not literal hex colors')
assert.equal(/\brgba?\(/.test(source), false, 'client CSS/UI uses theme tokens, not literal rgb colors')
assert.equal(/@deepseek-ai\/dsh-client-/.test(source), false, 'client does not import Harness Client packages')

for (const cleanup of cleanups.reverse()) cleanup()
console.log(`client static checks passed: ${zhKeys.length} locale keys, ${registrations.length} slot registrations, ${used.size} literal keys checked`)
