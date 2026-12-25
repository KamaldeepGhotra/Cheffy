import { describe, it, expect } from 'vitest'
import { defaultPlanEntry } from './planDefaults.js'

const weekStart = new Date(2026, 8, 7) // Monday Sep 7
const wednesday = new Date(2026, 8, 9)
const entry = (day, assigned_to_id) => ({ id: day * 10 + 1, day, assigned_to_id, servings: 1 })

describe('defaultPlanEntry', () => {
  it('lands on today in an empty week, assigned to me, one serving', () => {
    expect(defaultPlanEntry({ entries: [], weekStart, today: wednesday, meId: 'kam' }))
      .toEqual({ day: 2, assignedToId: 'kam', servings: 1 })
  })

  it('moves to the next free day when I already have a meal today', () => {
    const entries = [entry(2, 'kam'), entry(3, 'kam')]
    expect(defaultPlanEntry({ entries, weekStart, today: wednesday, meId: 'kam' }).day).toBe(4)
  })

  it("ignores the other person's meals and planned meals without a day", () => {
    const entries = [entry(2, 'sam'), { id: 99, day: null, assigned_to_id: 'kam', servings: 1 }]
    expect(defaultPlanEntry({ entries, weekStart, today: wednesday, meId: 'kam' }).day).toBe(2)
  })

  it('falls back to today when every later day is taken', () => {
    const entries = [2, 3, 4, 5, 6].map((d) => entry(d, 'kam'))
    expect(defaultPlanEntry({ entries, weekStart, today: wednesday, meId: 'kam' }).day).toBe(2)
  })

  it('starts from Monday when the week being planned is not this one', () => {
    const nextWeek = new Date(2026, 8, 14)
    expect(defaultPlanEntry({ entries: [], weekStart: nextWeek, today: wednesday, meId: 'kam' }).day).toBe(0)
  })

  it('accepts the week start as a YYYY-MM-DD string too', () => {
    expect(defaultPlanEntry({ entries: [], weekStart: '2026-09-07', today: wednesday, meId: 'kam' }).day).toBe(2)
  })
})
