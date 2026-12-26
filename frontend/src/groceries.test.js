import { describe, expect, it } from 'vitest'
import { basicsText, groceryLabel, withSuggestion } from './groceries.js'

const on = (...names) => names.map((name) => ({ name, on: true }))

describe('basicsText', () => {
  it('names three and counts the rest', () => {
    const basics = [...on('salt and pepper', 'cooking oil', 'sugar', 'flour', 'vinegar'), { name: 'butter', on: false }]
    expect(basicsText(basics)).toBe('We assume you have salt, oil, sugar and 2 more.')
  })

  it('names them all when there are few', () => {
    expect(basicsText(on('sugar', 'flour', 'butter'))).toBe('We assume you have sugar, flour and butter.')
    expect(basicsText(on('sugar'))).toBe('We assume you have sugar.')
    expect(basicsText([{ name: 'sugar', on: false }])).toBe("We don't assume you have anything.")
  })
})

describe('groceryLabel', () => {
  it('reads like a shopping list', () => {
    expect(['egg', 'canned tomato', 'chicken breast'].map(groceryLabel)).toEqual(['Eggs', 'Canned tomatoes', 'Chicken breast'])
  })
})

describe('withSuggestion', () => {
  it('replaces only the name being typed and keeps its amount', () => {
    const typed = [{ name: 'rice', quantity: null }, { name: 'chicken br', quantity: 1, unit: 'lb' }]
    expect(withSuggestion(typed, 'chicken breast')).toEqual([typed[0], { name: 'chicken breast', quantity: 1, unit: 'lb' }])
  })
})
