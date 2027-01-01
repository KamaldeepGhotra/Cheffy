import { getToken, refresh, signOut } from './session.js'
import { startOfWeek, toISODate } from './week.js'

const BASE_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8000'

async function send(path, token, { body, headers, ...options }) {
  try {
    return await fetch(`${BASE_URL}${path}`, {
      ...options,
      headers: {
        ...headers,
        ...(token && { Authorization: `Bearer ${token}` }),
        ...(body !== undefined && { 'Content-Type': 'application/json' }),
      },
      ...(body !== undefined && { body: JSON.stringify(body) }),
    })
  } catch {
    throw new Error("Can't reach Cheffy right now. Check your connection and try again.")
  }
}

// Every call goes through here. `body` is a plain object and is sent as JSON.
// Non-2xx responses throw an Error carrying the server's `detail` message and the status;
// 204 responses resolve to undefined.
async function request(path, options = {}) {
  let response = await send(path, await getToken(), options)
  if (response.status === 401) {
    // The token may just have run out. Throws, and stays signed in, if Supabase can't be reached.
    const token = await refresh()
    if (token) response = await send(path, token, options)
    if (response.status === 401) await signOut()
  }
  if (!response.ok) {
    const errorBody = await response.json().catch(() => ({}))
    const detail = typeof errorBody.detail === 'string' ? errorBody.detail : undefined
    const error = new Error(detail ?? (response.statusText || `Request failed with status ${response.status}`))
    error.status = response.status
    throw error
  }
  if (response.status === 204) return undefined
  return response.json()
}

// A free server sleeps when nobody uses it. Called while someone is still signing in.
export function wakeServer() {
  fetch(`${BASE_URL}/health`).catch(() => {})
}

// The signed-in person and their kitchen. The first call ever creates both.
export async function getMe() {
  // The week on this person's calendar, so a new demo kitchen plans its meals in it.
  const params = new URLSearchParams({ this_week: toISODate(startOfWeek(new Date())) })
  return request(`/me?${params}`)
}

export async function updateMe(displayName) {
  return request('/me', { method: 'PATCH', body: { display_name: displayName } })
}

// Everything this person can pick from, and what they picked.
export async function getTastes() {
  return request('/me/tastes')
}

export async function saveTastes({ likes, avoid }) {
  return request('/me/tastes', { method: 'PUT', body: { likes, avoid } })
}

export async function renameKitchen(name) {
  return request('/households', { method: 'PATCH', body: { name } })
}

export async function resetInviteCode() {
  return request('/households/invite-code', { method: 'POST' })
}

export async function getInvite(code) {
  return request(`/households/invites/${encodeURIComponent(code)}`)
}

// Leave bringItems out when there was nothing to ask. A 409 means the kitchen changed since.
export async function joinKitchen(code, bringItems) {
  return request('/households/join', { method: 'POST', body: { code, bring_items: bringItems } })
}

export async function leaveKitchen() {
  return request('/households/leave', { method: 'POST' })
}

// Leave the amount null for "have it".
export async function addInventoryItem({ ingredientName, quantity, unit }) {
  return request('/inventory', {
    method: 'POST',
    body: { ingredient_name: ingredientName, quantity, unit: unit ?? '' },
  })
}

export async function listInventory() {
  return request('/inventory')
}

export async function searchIngredients(query) {
  const params = new URLSearchParams({ q: query })
  return request(`/ingredients/search?${params}`)
}

export async function deleteInventoryItem(itemId) {
  return request(`/inventory/${itemId}`, { method: 'DELETE' })
}

// Fields left out are left alone. The row can merge into another one with the same unit.
export async function updateInventoryItem(itemId, fields) {
  return request(`/inventory/${itemId}`, { method: 'PATCH', body: fields })
}

// What this kitchen always has: [{ name, on }].
export async function getBasics() {
  return request('/basics')
}

export async function changeBasic(name, on) {
  return request('/basics', { method: 'PATCH', body: { name, on } })
}

// What is in the spice rack, the same way. The first one is "all of them".
export async function getSeasonings() {
  return request('/seasonings')
}

export async function changeSeasoning(name, on) {
  return request('/seasonings', { method: 'PATCH', body: { name, on } })
}

export async function getMealPlan(weekStart) {
  const params = new URLSearchParams({ week_start: weekStart })
  return request(`/meal-plan?${params}`)
}

export async function addMealPlanEntry({ weekStart, day, recipeId, servings, assignedToId }) {
  return request('/meal-plan', {
    method: 'POST',
    body: {
      week_start: weekStart,
      day,
      recipe_id: recipeId,
      servings,
      assigned_to_id: assignedToId,
    },
  })
}

export async function deleteMealPlanEntry(entryId) {
  return request(`/meal-plan/${entryId}`, { method: 'DELETE' })
}

// Fields left out are left alone; pass null to clear day or assigned_to_id.
export async function updateMealPlanEntry(entryId, fields) {
  return request(`/meal-plan/${entryId}`, { method: 'PATCH', body: fields })
}

// Takes the meal's ingredients out of the groceries. `check` lists those that may be used up.
export async function cookMealPlanEntry(entryId) {
  return request(`/meal-plan/${entryId}/cook`, { method: 'POST' })
}

// Cooks a recipe today, planned or not. `planned` says whether it was.
export async function cookRecipe({ recipeId, weekStart, day }) {
  return request('/meal-plan/cook', { method: 'POST', body: { recipe_id: recipeId, week_start: weekStart, day } })
}

export async function markUsedUp(entryId, itemId) {
  return request(`/meal-plan/${entryId}/used-up`, { method: 'POST', body: { item_id: itemId } })
}

// `remove` also takes the meal off the plan, for one that was cooked without being planned.
export async function uncookMealPlanEntry(entryId, remove = false) {
  return request(`/meal-plan/${entryId}/cook${remove ? '?remove=true' : ''}`, { method: 'DELETE' })
}

// Filters left out are off. Recipes that don't state a value never match a filter on it.
export async function searchRecipes({ q, maxMinutes, nutrition = [], kind, group, page = 1 }) {
  const params = new URLSearchParams({ q, page })
  if (maxMinutes) params.set('max_minutes', maxMinutes)
  if (kind) params.set('kind', kind)
  if (group) params.set('group', group)
  for (const value of nutrition) params.append('nutrition', value)
  return request(`/recipes?${params}`)
}

// The start of each group on the Recipes tab. `searchRecipes` with `group` has the rest.
export async function getRecipeHome() {
  return request('/recipes/home')
}

export async function getRecipe(recipeId) {
  return request(`/recipes/${recipeId}`)
}

// Reads a recipe from `url`, or ingredient lines someone typed. Saves nothing.
export async function previewRecipe({ url, ingredients }) {
  return request('/recipes/preview', { method: 'POST', body: { url, ingredients } })
}

export async function saveRecipe(recipe) {
  return request('/recipes', { method: 'POST', body: recipe })
}

// Editing a library recipe returns this kitchen's own new copy.
export async function updateRecipe(recipeId, recipe) {
  return request(`/recipes/${recipeId}`, { method: 'PATCH', body: recipe })
}

export async function deleteRecipe(recipeId) {
  return request(`/recipes/${recipeId}`, { method: 'DELETE' })
}

// { items, plan }: what was put on the list, and what planned meals still need beyond that.
export async function getShopping() {
  return request(`/shopping?today=${toISODate(new Date())}`)
}

export async function addShopping(items) {
  return request('/shopping', { method: 'POST', body: items.map(({ name, quantity, unit }) => ({ name, quantity, unit })) })
}

export async function addMissingToShopping(recipeId) {
  return request(`/shopping/recipes/${recipeId}`, { method: 'POST' })
}

export async function deleteShoppingItem(itemId) {
  return request(`/shopping/${itemId}`, { method: 'DELETE' })
}

// Ticks a line off and moves food into the groceries. The answer is what `undoBuy` needs.
export async function buyShopping({ id, name, quantity, unit, recipes }) {
  return request('/shopping/buy', { method: 'POST', body: id ? { item_id: id } : { line: { name, quantity, unit, recipes } } })
}

export async function undoBuy(bought) {
  return request('/shopping/undo', { method: 'POST', body: bought })
}
