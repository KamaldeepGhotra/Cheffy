import { describe, expect, it } from 'vitest'
import { shoppingGroups } from './shoppingList.js'

const item = (id, ...recipes) => ({ id, recipes })

describe('shoppingGroups', () => {
  it('puts recipes first, then typed things, then the plan', () => {
    const plan = [{ ingredient_id: 9, recipes: ['Soup'] }]
    const groups = shoppingGroups({ items: [item(1), item(2, 'Pie'), item(3, 'Pie', 'Stew'), item(4, 'Pie')], plan })
    expect(groups.map(({ title, lines }) => [title, lines.map((line) => line.id)])).toEqual([
      ['For Pie', [2, 4]], ['For Pie and Stew', [3]], ['Added by you', [1]], ['For your plan', [undefined]],
    ])
  })

  it('leaves out empty groups', () => {
    expect(shoppingGroups({ items: [], plan: [] })).toEqual([])
  })
})
