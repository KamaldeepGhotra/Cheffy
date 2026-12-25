export const MEMBERS = ['Kam']

const KEY = 'cheffy.me'

// 'Kam' | null. Anything else in storage is treated as not chosen.
export function getMe() {
  try {
    const value = localStorage.getItem(KEY)
    return MEMBERS.includes(value) ? value : null
  } catch {
    return null
  }
}

export function setMe(name) {
  try {
    localStorage.setItem(KEY, name)
  } catch {}
}
