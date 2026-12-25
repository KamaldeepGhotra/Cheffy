// The recipe's meal in this week's plan, or null. Cooked meals don't count: the recipe can be planned again.
export function plannedEntry(entries, recipeId) {
  return entries.find((entry) => entry.recipe_id === recipeId && !entry.cooked_at) ?? null
}
