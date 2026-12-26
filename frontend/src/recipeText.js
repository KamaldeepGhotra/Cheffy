export const KINDS = { meal: 'Meal', side: 'Side or sauce', bread: 'Bread', dessert: 'Dessert', drink: 'Drink' }

export function missingText(names) {
  if (names.length === 0) return 'You have everything'
  const more = names.length - 3
  return `Missing ${names.slice(0, 3).join(', ')}${more > 0 ? ` +${more} more` : ''}`
}

// "You have 5 of 6. Missing butter", for a card with its match.
export function matchText({ needed, missing }) {
  if (missing.length === 0) return 'You have everything'
  return `You have ${needed - missing.length} of ${needed}. ${missingText(missing)}`
}

function amount(quantity, unit) {
  const number = Number(quantity.toFixed(2))
  return unit === 'each' ? `${number}` : `${number} ${unit}`
}

// For an ingredient that is on hand, but less of it than the recipe asks for.
export function shortText({ quantity, unit, have_only: have }) {
  return have == null ? null : `Needs ${amount(quantity, unit)}, you have ${amount(have, unit)}`
}

function timeText(minutes) {
  if (minutes < 60) return `${minutes} min`
  const rest = minutes % 60
  return `${Math.floor(minutes / 60)} h${rest ? ` ${rest} min` : ''}`
}

export function cardMeta({ minutes, servings, servings_estimated: estimated }) {
  const serves = `serves ${estimated ? 'about ' : ''}${servings}`
  return minutes ? `${timeText(minutes)} · ${serves}` : serves
}

// One line per serving, or null when the recipe had too little detail to work it out.
export function nutritionText({ calories, protein, fat, carbs }) {
  if (calories == null) return null
  const grams = { protein, fat, carbs }
  return [
    `${Math.round(calories)} kcal`,
    ...Object.entries(grams).filter(([, value]) => value != null).map(([name, value]) => `${Math.round(value)} g ${name}`),
  ].join(' · ')
}

// The list numbers the steps itself, so "1. Chop" would show two numbers.
export function stepTexts(steps) {
  return steps.map((step) => step.replace(/^\s*\d+[.)]\s+/, ''))
}
