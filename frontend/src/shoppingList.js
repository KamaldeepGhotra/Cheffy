// The list under headings: what each recipe was missing, what someone typed, and what the plan needs.
export function shoppingGroups({ items, plan }) {
  const groups = new Map()
  for (const item of items.filter((item) => item.recipes.length > 0)) {
    const title = `For ${item.recipes.join(' and ')}`
    groups.set(title, [...(groups.get(title) ?? []), item])
  }
  const typed = items.filter((item) => item.recipes.length === 0)
  return [
    ...[...groups].map(([title, lines]) => ({ title, lines })),
    { title: 'Added by you', lines: typed },
    { title: 'For your plan', lines: plan, isPlan: true },
  ].filter((group) => group.lines.length > 0)
}

export function lineKey(line) {
  return line.id ? `item-${line.id}` : `plan-${line.ingredient_id}-${line.unit}`
}
