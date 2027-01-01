// What most kitchens have, for tapping on and off. Names are as the server stores them.
export const AISLES = {
  'Fruit and vegetables': [
    'onion', 'garlic', 'tomato', 'potato', 'carrot', 'bell pepper', 'broccoli', 'spinach', 'mushroom', 'celery',
    'cucumber', 'zucchini', 'green onion', 'lemon', 'ginger', 'parsley', 'cilantro',
  ],
  'Meat and fish': ['chicken breast', 'chicken thigh', 'ground beef', 'bacon', 'sausage', 'salmon', 'shrimp', 'tuna'],
  'Dairy and eggs': ['egg', 'milk', 'butter', 'cheddar', 'parmesan', 'mozzarella', 'heavy cream', 'sour cream', 'yogurt'],
  Cupboard: [
    'rice', 'spaghetti', 'bread', 'olive oil', 'canned tomato', 'tomato paste', 'chicken broth', 'black bean',
    'chickpea', 'soy sauce', 'honey', 'mayonnaise',
  ],
}

const PLURAL = new Set(['red pepper flake', 'egg', 'mushroom', 'canned tomato', 'black bean', 'chickpea'])

export function groceryLabel(name) {
  const text = PLURAL.has(name) ? `${name}${name.endsWith('o') ? 'es' : 's'}` : name
  return text[0].toUpperCase() + text.slice(1)
}

const SHORT = { 'salt and pepper': 'salt', 'cooking oil': 'oil' }

// "We assume you have salt, oil, sugar and 5 more."
export function basicsText(basics) {
  const names = basics.filter((basic) => basic.on).map((basic) => SHORT[basic.name] ?? basic.name)
  if (names.length === 0) return "We don't assume you have anything."
  const last = names.length > 3 ? `${names.length - 3} more` : names.pop()
  const first = names.slice(0, 3)
  return `We assume you have ${first.length ? `${first.join(', ')} and ` : ''}${last}.`
}

export const ALL_SEASONINGS = 'dried herbs and spices'

export function seasoningsText(seasonings) {
  const count = seasonings.filter((seasoning) => seasoning.on).length
  if (seasonings[0].on) return "Tell us your seasonings. Until then we assume you have them all."
  return `You have ${count} seasoning${count === 1 ? '' : 's'}.`
}

// The items to add once a suggestion replaces the name being typed, which is the last one.
export function withSuggestion(items, name) {
  return [...items.slice(0, -1), { ...items.at(-1), name }]
}
