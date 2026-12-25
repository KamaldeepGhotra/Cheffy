// Turns recipes into form fields and back. Ingredients and steps are edited as plain lines.

const MAX_LINES = 100
const MAX_INGREDIENT = 500
const MAX_STEP = 2000

export const EMPTY_FIELDS = { name: '', kind: 'meal', servings: '', minutes: '', ingredients: '', steps: '' }

export function lines(text) {
  return text.split('\n').map((line) => line.replace(/\s+/g, ' ').trim()).filter(Boolean)
}

function toFields({ name, kind = 'meal', servings, minutes, steps }, ingredients) {
  return {
    name,
    kind,
    servings: servings == null ? '' : String(servings),
    minutes: minutes == null ? '' : String(minutes),
    ingredients: ingredients.join('\n'),
    steps: steps.join('\n'),
  }
}

export function fromDraft(draft) {
  return toFields(draft, draft.ingredients.map((line) => line.text))
}

export function fromRecipe(recipe) {
  return toFields(recipe, recipe.ingredients.map((item) => item.raw_text))
}

// `draft` is what a page said, if the recipe came from one.
export function toPayload(householdId, fields, draft = null) {
  const payload = {
    household_id: householdId,
    name: fields.name.trim(),
    kind: fields.kind,
    servings: Number(fields.servings),
    minutes: fields.minutes === '' ? null : Number(fields.minutes),
    ingredients: lines(fields.ingredients),
    steps: lines(fields.steps),
  }
  if (!draft) return payload
  payload.source_url = draft.source_url
  // The page's numbers are for its own recipe, split its own way.
  const stated = fromDraft(draft)
  const same = fields.ingredients === stated.ingredients && (stated.servings === '' || fields.servings === stated.servings)
  if (!same) return payload
  const { calories, protein, fat, carbs } = draft
  return { ...payload, calories, protein, fat, carbs }
}

function wholeNumber(text, max) {
  return /^\d+$/.test(text) && Number(text) >= 1 && Number(text) <= max
}

// The first thing to fix before this can be saved, or null.
export function problem(fields) {
  const ingredients = lines(fields.ingredients)
  const steps = lines(fields.steps)
  if (!fields.name.trim()) return 'Give the recipe a name.'
  if (!wholeNumber(fields.servings, 100)) return 'Say how many it serves, from 1 to 100.'
  if (fields.minutes !== '' && !wholeNumber(fields.minutes, 20000)) return 'Give the time in whole minutes, or leave it empty.'
  if (ingredients.length === 0) return 'Add at least one ingredient.'
  if (ingredients.length > MAX_LINES || steps.length > MAX_LINES) return 'Keep it to 100 ingredients and 100 steps.'
  if (ingredients.some((line) => line.length > MAX_INGREDIENT)) return 'One of the ingredient lines is too long.'
  if (steps.some((line) => line.length > MAX_STEP)) return 'One of the steps is too long. Split it over two lines.'
  return null
}

export function readingText({ quantity, unit, name }) {
  if (!name) return 'not understood'
  if (quantity === null) return `${name}, no amount`
  return [quantity, unit === 'each' ? null : unit, name].filter((part) => part !== null).join(' ')
}

export function toLink(text) {
  const link = text.trim()
  return /^[a-z][a-z\d+.-]*:/i.test(link) ? link : `https://${link}`
}
