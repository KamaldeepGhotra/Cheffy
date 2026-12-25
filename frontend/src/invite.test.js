import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { clearInvite, formatCode, inviteLink, parseCode, pendingInvite, takeInviteFromUrl } from './invite.js'

describe('parseCode', () => {
  it.each([
    'ABC234', 'abc-234', ' ABC 234 ', 'https://cheffy.test/?join=ABC234', 'https://cheffy.test/?a=1&join=abc-234#top',
  ])('reads %s', (text) => expect(parseCode(text)).toBe('ABC234'))

  it.each(['', 'ABC23', 'ABC2345', 'ABC230', 'ABCO34', 'ABC231', 'ABCI34', 'ABCL34', 'https://cheffy.test/', null])(
    'refuses %s', (text) => expect(parseCode(text)).toBeNull())
})

it('writes codes and links', () => {
  expect(formatCode('ABC234')).toBe('ABC-234')
  expect(inviteLink('ABC234', 'https://cheffy.test')).toBe('https://cheffy.test/?join=ABC234')
})

describe('an invite in the address', () => {
  const replaceState = vi.fn()

  function visit(href) {
    vi.stubGlobal('window', { location: { href }, history: { state: null, replaceState } })
  }

  beforeEach(() => {
    replaceState.mockReset()
    const saved = new Map()
    vi.stubGlobal('sessionStorage', {
      getItem: (key) => saved.get(key) ?? null,
      setItem: (key, value) => saved.set(key, value),
      removeItem: (key) => saved.delete(key),
    })
  })
  afterEach(() => vi.unstubAllGlobals())

  it('is kept for after signing in and leaves the address bar', () => {
    visit('https://cheffy.test/?join=abc-234&x=1')
    takeInviteFromUrl()
    expect(pendingInvite()).toBe('ABC234')
    expect(replaceState).toHaveBeenCalledWith(null, '', 'https://cheffy.test/?x=1')
    visit('https://cheffy.test/')
    takeInviteFromUrl()
    expect(pendingInvite()).toBe('ABC234')
    clearInvite()
    expect(pendingInvite()).toBeNull()
  })

  it('is ignored when it is not a code', () => {
    visit('https://cheffy.test/?join=hello')
    takeInviteFromUrl()
    expect(pendingInvite()).toBeNull()
  })
})
