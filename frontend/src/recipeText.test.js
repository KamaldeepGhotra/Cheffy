import { describe, expect, it } from 'vitest'
import { cardMeta, missingText, nutritionText, stepTexts } from './recipeText.js'

describe('missingText', () => {
  it('names up to three things', () => {
    expect(missingText([])).toBe('You have everything')
    expect(missingText(['leek'])).toBe('Missing: leek')
    expect(missingText(['a', 'b', 'c', 'd', 'e'])).toBe('Missing: a, b, c +2 more')
  })
})

describe('cardMeta', () => {
  it('says about when servings are a guess and skips an unknown time', () => {
    expect(cardMeta({ minutes: 30, servings: 4, servings_estimated: false })).toBe('30 min · serves 4')
    expect(cardMeta({ minutes: null, servings: 4, servings_estimated: true })).toBe('serves about 4')
    expect(cardMeta({ minutes: 150, servings: 1, servings_estimated: false })).toBe('2 h 30 min · serves 1')
  })
})

describe('nutritionText', () => {
  it('is null when unknown, and lists only what is known', () => {
    expect(nutritionText({ calories: null, protein: null, fat: null, carbs: null })).toBeNull()
    expect(nutritionText({ calories: 348.5, protein: 14.3, fat: 14.8, carbs: 42.3 })).toBe(
      '349 kcal · 14 g protein · 15 g fat · 42 g carbs',
    )
    expect(nutritionText({ calories: 200, protein: null, fat: null, carbs: null })).toBe('200 kcal')
  })
})

describe('stepTexts', () => {
  it('drops numbers the list will add again', () => {
    expect(stepTexts(['1. Chop.', '2) Boil.', '350 g goes in.'])).toEqual(['Chop.', 'Boil.', '350 g goes in.'])
  })
})
