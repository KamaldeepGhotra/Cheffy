// Invite codes, typed in or arriving in a link like https://<app>/?join=ABC234.

const KEY = 'cheffy.invite'
// The server's alphabet: no 0/O and no 1/I/L.
const CODE = /^[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{6}$/

export function parseCode(text) {
  const typed = String(text ?? '')
  const fromLink = /[?&]join=([^&#]*)/.exec(typed)
  const code = (fromLink ? fromLink[1] : typed).replace(/[\s-]/g, '').toUpperCase()
  return CODE.test(code) ? code : null
}

export function formatCode(code) {
  return `${code.slice(0, 3)}-${code.slice(3)}`
}

export function inviteLink(code, origin = window.location.origin) {
  return `${origin}/?join=${code}`
}

// Moves the code out of the address and keeps it in this tab, so it survives the trip to Google.
export function takeInviteFromUrl() {
  const url = new URL(window.location.href)
  if (!url.searchParams.has('join')) return
  const code = parseCode(url.searchParams.get('join'))
  try {
    if (code) sessionStorage.setItem(KEY, code)
  } catch {}
  url.searchParams.delete('join')
  window.history.replaceState(window.history.state, '', url.toString())
}

export function pendingInvite() {
  try {
    return parseCode(sessionStorage.getItem(KEY))
  } catch {
    return null
  }
}

export function clearInvite() {
  try {
    sessionStorage.removeItem(KEY)
  } catch {}
}
