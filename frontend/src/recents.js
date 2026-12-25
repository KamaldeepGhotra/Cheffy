// The last things added to a kitchen's inventory, for adding them again with one tap.
// Kept in this browser and per kitchen, so changing kitchens or people never mixes them.

const KEY = 'cheffy.recentAdds'

export function loadRecents(kitchenId) {
  try {
    return JSON.parse(localStorage.getItem(`${KEY}.${kitchenId}`)) ?? []
  } catch {
    return []
  }
}

export function saveRecents(kitchenId, recents) {
  try {
    localStorage.setItem(`${KEY}.${kitchenId}`, JSON.stringify(recents))
  } catch {}
}

export function clearRecents() {
  try {
    Object.keys(localStorage).filter((key) => key.startsWith(KEY)).forEach((key) => localStorage.removeItem(key))
  } catch {}
}
