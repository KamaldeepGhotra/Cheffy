import { describe, it, expect } from 'vitest'
import { plannedEntry } from './planState.js'

const entry = (id, recipe_id, fields) => ({ id, recipe_id, day: null, cooked_at: null, ...fields })

describe('plannedEntry', () => {
  it('finds a meal whether or not it has a day', () => {
    expect(plannedEntry([entry(1, 7)], 7).id).toBe(1)
    expect(plannedEntry([entry(2, 7, { day: 3 })], 7).id).toBe(2)
  })

  it('returns null when the recipe is not planned', () => {
    expect(plannedEntry([entry(1, 7)], 8)).toBeNull()
  })

  it('skips meals that are already cooked', () => {
    const cooked = entry(1, 7, { cooked_at: '2026-12-25T18:00:00' })
    expect(plannedEntry([cooked], 7)).toBeNull()
    expect(plannedEntry([cooked, entry(2, 7)], 7).id).toBe(2)
  })
})
