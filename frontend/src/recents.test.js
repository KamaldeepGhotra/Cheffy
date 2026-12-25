import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { clearRecents, loadRecents, saveRecents } from './recents.js'

// Entries are own properties, as in a browser's localStorage.
class FakeStorage {
  getItem(key) { return Object.hasOwn(this, key) ? this[key] : null }
  setItem(key, value) { this[key] = String(value) }
  removeItem(key) { delete this[key] }
}

beforeEach(() => vi.stubGlobal('localStorage', new FakeStorage()))
afterEach(() => vi.unstubAllGlobals())

const EGGS = [{ name: 'egg', quantity: 12, unit: 'each' }]

it('keeps each kitchen apart', () => {
  saveRecents(1, EGGS)
  expect(loadRecents(1)).toEqual(EGGS)
  expect(loadRecents(2)).toEqual([])
})

it('forgets every kitchen on signing out, and nothing else', () => {
  localStorage.setItem('cheffy.recentAdds', '[]') // from before kitchens
  localStorage.setItem('cheffy.session', 'x')
  saveRecents(1, EGGS)
  saveRecents(2, EGGS)
  clearRecents()
  expect(Object.keys(localStorage)).toEqual(['cheffy.session'])
})
