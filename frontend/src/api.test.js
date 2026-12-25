import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  addInventoryItem,
  cookMealPlanEntry,
  deleteInventoryItem,
  deleteRecipe,
  getRecipe,
  getRecipeHome,
  getWeekGroceryList,
  listInventory,
  previewRecipe,
  saveRecipe,
  searchRecipes,
  uncookMealPlanEntry,
  updateInventoryItem,
  updateMealPlanEntry,
  updateRecipe,
} from './api.js'

function respond(status, body, statusText = '') {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText,
    json: body === undefined ? () => Promise.reject(new SyntaxError('empty')) : () => Promise.resolve(body),
  }
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
})

describe('request helper', () => {
  it('reads the base URL from VITE_API_URL', async () => {
    vi.stubEnv('VITE_API_URL', 'https://cheffy-api.example.com')
    vi.resetModules()
    const { listInventory: listInventoryHosted } = await import('./api.js')
    const fetchMock = vi.fn().mockResolvedValue(respond(200, []))
    vi.stubGlobal('fetch', fetchMock)

    await listInventoryHosted('roommates')

    expect(fetchMock.mock.calls[0][0]).toBe('https://cheffy-api.example.com/inventory?household_id=roommates')
  })

  it('sends JSON bodies with the right header and parses the response', async () => {
    const fetchMock = vi.fn().mockResolvedValue(respond(201, { id: 1 }))
    vi.stubGlobal('fetch', fetchMock)

    const result = await addInventoryItem({ householdId: 'roommates', ingredientName: 'eggs', quantity: 12, unit: 'each' })

    expect(result).toEqual({ id: 1 })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://localhost:8000/inventory')
    expect(init.method).toBe('POST')
    expect(init.headers['Content-Type']).toBe('application/json')
    expect(JSON.parse(init.body)).toEqual({ household_id: 'roommates', ingredient_name: 'eggs', quantity: 12, unit: 'each' })
  })

  it('encodes query parameters', async () => {
    const fetchMock = vi.fn().mockResolvedValue(respond(200, []))
    vi.stubGlobal('fetch', fetchMock)

    await listInventory('room mates&co')

    expect(fetchMock.mock.calls[0][0]).toMatch(/\/inventory\?household_id=room\+mates%26co$/)
    expect(fetchMock.mock.calls[0][1].body).toBeUndefined()
  })

  it('resolves 204 to undefined', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(respond(204, undefined)))

    await expect(deleteInventoryItem(3)).resolves.toBeUndefined()
  })

  it("throws the server's detail message on a non-2xx response", async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(respond(502, { detail: 'Recipe service unavailable, try again' }, 'Bad Gateway')))

    await expect(searchRecipes({ householdId: 'roommates', q: 'pad thai' })).rejects.toThrow('Recipe service unavailable, try again')
  })

  it('falls back to the status text when the error body is not JSON', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(respond(500, undefined, 'Internal Server Error')))

    await expect(listInventory('roommates')).rejects.toThrow('Internal Server Error')
  })

  it('falls back to the status code when the status text is empty, as over HTTP/2', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(respond(503, undefined, '')))

    await expect(listInventory('roommates')).rejects.toThrow('Request failed with status 503')
  })

  it('falls back to the status text when detail is not a string', async () => {
    const validationError = { detail: [{ loc: ['body', 'servings'], msg: 'field required' }] }
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(respond(422, validationError, 'Unprocessable Entity')))

    await expect(searchRecipes({ householdId: 'roommates', q: '' })).rejects.toThrow('Unprocessable Entity')
  })

  it('sends only the given meal plan fields on PATCH, keeping an explicit null', async () => {
    const fetchMock = vi.fn().mockResolvedValue(respond(200, { id: 7, day: null }))
    vi.stubGlobal('fetch', fetchMock)

    await updateMealPlanEntry(7, { day: null })

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://localhost:8000/meal-plan/7')
    expect(init.method).toBe('PATCH')
    expect(JSON.parse(init.body)).toEqual({ day: null })
  })
})

describe('weekly loop endpoints', () => {
  function stub(body = {}) {
    const fetchMock = vi.fn().mockResolvedValue(respond(200, body))
    vi.stubGlobal('fetch', fetchMock)
    return fetchMock
  }

  it('sends the current week with the grocery list', async () => {
    const fetchMock = stub()
    await getWeekGroceryList({ householdId: 'h', weekStart: '2027-01-04', currentWeek: '2026-12-28' })
    expect(fetchMock.mock.calls[0][0]).toMatch(
      /\/grocery-list\?household_id=h&week_start=2027-01-04&current_week=2026-12-28$/,
    )
  })

  it('cooks and undoes on the same path', async () => {
    const fetchMock = stub()
    await cookMealPlanEntry(7)
    await uncookMealPlanEntry(7)
    expect(fetchMock.mock.calls.map(([url, init]) => [url.replace(/^.*8000/, ''), init.method])).toEqual([
      ['/meal-plan/7/cook', 'POST'],
      ['/meal-plan/7/cook', 'DELETE'],
    ])
  })

  it('patches an inventory amount', async () => {
    const fetchMock = stub()
    await updateInventoryItem(3, { quantity: 2, unit: 'lb' })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toMatch(/\/inventory\/3$/)
    expect(init.method).toBe('PATCH')
    expect(JSON.parse(init.body)).toEqual({ quantity: 2, unit: 'lb' })
  })
})

describe('recipe library endpoints', () => {
  function stub() {
    const fetchMock = vi.fn().mockResolvedValue(respond(200, {}))
    vi.stubGlobal('fetch', fetchMock)
    return () => fetchMock.mock.calls.map(([url, init]) => [url.replace(/^.*8000/, ''), init?.method])
  }

  it('sends only the filters that are on', async () => {
    const calls = stub()
    await searchRecipes({ householdId: 'h', q: 'rice & peas' })
    await searchRecipes({ householdId: 'h', q: '', maxMinutes: 30, nutrition: ['high_protein', 'lower_calorie'], kind: 'meal', page: 2 })
    expect(calls().map(([path]) => path)).toEqual([
      '/recipes?household_id=h&q=rice+%26+peas&page=1',
      '/recipes?household_id=h&q=&page=2&max_minutes=30&kind=meal&nutrition=high_protein&nutrition=lower_calorie',
    ])
  })

  it('reads and deletes for one household', async () => {
    const calls = stub()
    await getRecipeHome('h')
    await getRecipe('h', 7)
    await deleteRecipe('h', 7)
    expect(calls()).toEqual([
      ['/recipes/home?household_id=h', undefined],
      ['/recipes/7?household_id=h', undefined],
      ['/recipes/7?household_id=h', 'DELETE'],
    ])
  })

  it('previews, saves and edits with the body as given', async () => {
    const calls = stub()
    await previewRecipe({ url: 'https://x.test' })
    await saveRecipe({ name: 'A' })
    await updateRecipe(7, { name: 'B' })
    expect(calls()).toEqual([
      ['/recipes/preview', 'POST'],
      ['/recipes', 'POST'],
      ['/recipes/7', 'PATCH'],
    ])
  })
})
