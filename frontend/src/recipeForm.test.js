import { describe, expect, it } from 'vitest'
import { EMPTY_FIELDS, fromDraft, fromRecipe, lines, problem, readingText, toLink, toPayload } from './recipeForm.js'

const DRAFT = {
  name: 'Soup',
  servings: 4,
  minutes: null,
  ingredients: [{ text: '2 onions' }, { text: 'salt to taste' }],
  steps: ['Chop.', 'Boil.'],
  calories: 300,
  protein: 12,
  fat: null,
  carbs: null,
  source_url: 'https://x.test/soup',
}

describe('fields and payload', () => {
  it('goes from a draft to fields and back', () => {
    const fields = fromDraft(DRAFT)
    expect(fields).toEqual({
      name: 'Soup', kind: 'meal', servings: '4', minutes: '', ingredients: '2 onions\nsalt to taste', steps: 'Chop.\nBoil.',
    })
    expect(toPayload('h', fields, DRAFT)).toEqual({
      household_id: 'h',
      name: 'Soup',
      kind: 'meal',
      servings: 4,
      minutes: null,
      ingredients: ['2 onions', 'salt to taste'],
      steps: ['Chop.', 'Boil.'],
      source_url: 'https://x.test/soup',
      calories: 300,
      protein: 12,
      fat: null,
      carbs: null,
    })
  })

  it('drops the stated nutrition once the recipe it described has changed', () => {
    const fields = fromDraft(DRAFT)
    expect(toPayload('h', { ...fields, servings: '8' }, DRAFT)).not.toHaveProperty('calories')
    expect(toPayload('h', { ...fields, ingredients: '2 onions' }, DRAFT)).not.toHaveProperty('calories')
    // Filling in a missing number changes nothing the page said.
    const unstated = { ...DRAFT, servings: null }
    expect(toPayload('h', { ...fromDraft(unstated), servings: '3' }, unstated).calories).toBe(300)
  })

  it('fills the form from a saved recipe', () => {
    const recipe = { ...DRAFT, kind: 'side', minutes: 25, ingredients: [{ raw_text: '2 onions' }] }
    expect(fromRecipe(recipe)).toMatchObject({ kind: 'side', minutes: '25', ingredients: '2 onions', steps: 'Chop.\nBoil.' })
  })

  it('ignores blank lines and extra spaces', () => {
    expect(lines(' 1  egg \n\n  \n2 cups rice')).toEqual(['1 egg', '2 cups rice'])
  })
})

describe('problem', () => {
  const good = { ...EMPTY_FIELDS, name: 'Soup', servings: '2', ingredients: '1 egg' }
  it('names the first thing to fix', () => {
    expect(problem(good)).toBeNull()
    expect(problem({ ...good, name: ' ' })).toMatch(/name/)
    expect(problem({ ...good, servings: '' })).toMatch(/serves/)
    expect(problem({ ...good, servings: '0' })).toMatch(/serves/)
    expect(problem({ ...good, servings: '2.5' })).toMatch(/serves/)
    expect(problem({ ...good, minutes: '-1' })).toMatch(/minutes/)
    expect(problem({ ...good, ingredients: '\n ' })).toMatch(/ingredient/)
    expect(problem({ ...good, ingredients: '1 egg\n'.repeat(101) })).toMatch(/100/)
    expect(problem({ ...good, steps: 'x'.repeat(2001) })).toMatch(/too long/)
  })
})

describe('readingText', () => {
  it('shows amount, unit and name', () => {
    expect(readingText({ quantity: 1.5, unit: 'cup', name: 'rice' })).toBe('1.5 cup rice')
    expect(readingText({ quantity: 2, unit: 'each', name: 'egg' })).toBe('2 egg')
    expect(readingText({ quantity: null, unit: null, name: 'salt' })).toBe('salt, no amount')
    expect(readingText({ quantity: null, unit: null, name: '' })).toBe('not understood')
  })
})

describe('toLink', () => {
  it('adds the part people leave off', () => {
    expect(toLink(' x.test/soup ')).toBe('https://x.test/soup')
    expect(toLink('http://x.test')).toBe('http://x.test')
  })
})
