const BASE_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8000'

// Every call goes through here. `body` is a plain object and is sent as JSON.
// Non-2xx responses throw an Error carrying the server's `detail` message;
// 204 responses resolve to undefined.
async function request(path, { body, ...options } = {}) {
  const response = await fetch(`${BASE_URL}${path}`, {
    ...options,
    ...(body !== undefined && {
      headers: { 'Content-Type': 'application/json', ...options.headers },
      body: JSON.stringify(body),
    }),
  })
  if (!response.ok) {
    const errorBody = await response.json().catch(() => ({}))
    const detail = typeof errorBody.detail === 'string' ? errorBody.detail : undefined
    throw new Error(detail ?? (response.statusText || `Request failed with status ${response.status}`))
  }
  if (response.status === 204) return undefined
  return response.json()
}

export async function addInventoryItem({ householdId, ingredientName, quantity, unit }) {
  return request('/inventory', {
    method: 'POST',
    body: { household_id: householdId, ingredient_name: ingredientName, quantity, unit },
  })
}

export async function listInventory(householdId) {
  const params = new URLSearchParams({ household_id: householdId })
  return request(`/inventory?${params}`)
}

export async function searchIngredients(householdId, query) {
  const params = new URLSearchParams({ household_id: householdId, q: query })
  return request(`/ingredients/search?${params}`)
}

export async function deleteInventoryItem(itemId) {
  return request(`/inventory/${itemId}`, { method: 'DELETE' })
}

// Fields left out are left alone. The row can merge into another one with the same unit.
export async function updateInventoryItem(itemId, fields) {
  return request(`/inventory/${itemId}`, { method: 'PATCH', body: fields })
}

export async function getMealPlan(householdId, weekStart) {
  const params = new URLSearchParams({ household_id: householdId, week_start: weekStart })
  return request(`/meal-plan?${params}`)
}

export async function addMealPlanEntry({ householdId, weekStart, day, recipeId, servings, assignedTo }) {
  return request('/meal-plan', {
    method: 'POST',
    body: {
      household_id: householdId,
      week_start: weekStart,
      day,
      recipe_id: recipeId,
      servings,
      assigned_to: assignedTo,
    },
  })
}

export async function deleteMealPlanEntry(entryId) {
  return request(`/meal-plan/${entryId}`, { method: 'DELETE' })
}

// Fields left out are left alone; pass null to clear day or assigned_to.
export async function updateMealPlanEntry(entryId, fields) {
  return request(`/meal-plan/${entryId}`, { method: 'PATCH', body: fields })
}

// Takes the meal's ingredients out of inventory. `check` lists what couldn't be converted.
export async function cookMealPlanEntry(entryId) {
  return request(`/meal-plan/${entryId}/cook`, { method: 'POST' })
}

export async function uncookMealPlanEntry(entryId) {
  return request(`/meal-plan/${entryId}/cook`, { method: 'DELETE' })
}

// Filters left out are off. Recipes that don't state a value never match a filter on it.
export async function searchRecipes({ householdId, q, maxMinutes, nutrition = [], kind, page = 1 }) {
  const params = new URLSearchParams({ household_id: householdId, q, page })
  if (maxMinutes) params.set('max_minutes', maxMinutes)
  if (kind) params.set('kind', kind)
  for (const value of nutrition) params.append('nutrition', value)
  return request(`/recipes?${params}`)
}

// The sections of the Recipes tab, ranked by what is in the kitchen.
export async function getRecipeHome(householdId) {
  const params = new URLSearchParams({ household_id: householdId })
  return request(`/recipes/home?${params}`)
}

export async function getRecipe(householdId, recipeId) {
  const params = new URLSearchParams({ household_id: householdId })
  return request(`/recipes/${recipeId}?${params}`)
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

export async function deleteRecipe(householdId, recipeId) {
  const params = new URLSearchParams({ household_id: householdId })
  return request(`/recipes/${recipeId}?${params}`, { method: 'DELETE' })
}

// The week's shopping list, derived from every uncooked meal planned or scheduled for it.
// currentWeek lets the server set stock aside for meals that come before weekStart.
export async function getWeekGroceryList({ householdId, weekStart, currentWeek }) {
  const params = new URLSearchParams({
    household_id: householdId,
    week_start: weekStart,
    current_week: currentWeek,
  })
  return request(`/grocery-list?${params}`)
}
