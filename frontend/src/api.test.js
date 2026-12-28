import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  addInventoryItem,
  buyShopping,
  cookMealPlanEntry,
  deleteInventoryItem,
  deleteRecipe,
  getMe,
  getRecipe,
  getRecipeHome,
  getTastes,
  listInventory,
  previewRecipe,
  saveRecipe,
  saveTastes,
  searchIngredients,
  searchRecipes,
  joinKitchen,
  uncookMealPlanEntry,
  updateInventoryItem,
  updateMealPlanEntry,
  updateRecipe,
} from './api.js'
import { getToken, refresh, signOut } from './session.js'

vi.mock('./session.js', () => ({ getToken: vi.fn(), refresh: vi.fn(), signOut: vi.fn() }))

beforeEach(() => {
  vi.resetAllMocks()
  getToken.mockResolvedValue('token-1')
})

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

    await listInventoryHosted()

    expect(fetchMock.mock.calls[0][0]).toBe('https://cheffy-api.example.com/inventory')
  })

  it('sends JSON bodies with the right header and parses the response', async () => {
    const fetchMock = vi.fn().mockResolvedValue(respond(201, { id: 1 }))
    vi.stubGlobal('fetch', fetchMock)

    const result = await addInventoryItem({ ingredientName: 'eggs', quantity: 12, unit: 'each' })

    expect(result).toEqual({ id: 1 })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://localhost:8000/inventory')
    expect(init.method).toBe('POST')
    expect(init.headers['Content-Type']).toBe('application/json')
    expect(JSON.parse(init.body)).toEqual({ ingredient_name: 'eggs', quantity: 12, unit: 'each' })
  })

  it('encodes query parameters', async () => {
    const fetchMock = vi.fn().mockResolvedValue(respond(200, []))
    vi.stubGlobal('fetch', fetchMock)

    await searchIngredients('mac & cheese')

    expect(fetchMock.mock.calls[0][0]).toMatch(/\/ingredients\/search\?q=mac\+%26\+cheese$/)
    expect(fetchMock.mock.calls[0][1].body).toBeUndefined()
  })

  it('resolves 204 to undefined', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(respond(204, undefined)))

    await expect(deleteInventoryItem(3)).resolves.toBeUndefined()
  })

  it("throws the server's detail message on a non-2xx response", async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(respond(502, { detail: 'Recipe service unavailable, try again' }, 'Bad Gateway')))

    await expect(searchRecipes({ q: 'pad thai' })).rejects.toThrow('Recipe service unavailable, try again')
  })

  it('falls back to the status text when the error body is not JSON', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(respond(500, undefined, 'Internal Server Error')))

    await expect(listInventory()).rejects.toThrow('Internal Server Error')
  })

  it('falls back to the status code when the status text is empty, as over HTTP/2', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(respond(503, undefined, '')))

    await expect(listInventory()).rejects.toThrow('Request failed with status 503')
  })

  it('falls back to the status text when detail is not a string', async () => {
    const validationError = { detail: [{ loc: ['body', 'servings'], msg: 'field required' }] }
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(respond(422, validationError, 'Unprocessable Entity')))

    await expect(searchRecipes({ q: '' })).rejects.toThrow('Unprocessable Entity')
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

  it('buys an item by id, and what the plan needs by its line', async () => {
    const fetchMock = stub()
    const line = { name: 'leek', quantity: 2, unit: 'each', recipes: ['Soup'] }
    await buyShopping({ id: 4, ...line })
    await buyShopping({ ...line, also_have: [] })
    expect(fetchMock.mock.calls.map(([, init]) => JSON.parse(init.body))).toEqual([{ item_id: 4 }, { line }])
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

  it('sends no amount when none was given', async () => {
    const fetchMock = vi.fn().mockResolvedValue(respond(201, { id: 1 }))
    vi.stubGlobal('fetch', fetchMock)
    await addInventoryItem({ ingredientName: 'eggs', quantity: null, unit: null })
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ ingredient_name: 'eggs', quantity: null, unit: '' })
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
    await searchRecipes({ q: 'rice & peas' })
    await searchRecipes({ q: '', maxMinutes: 30, nutrition: ['high_protein', 'lower_calorie'], kind: 'meal', page: 2 })
    expect(calls().map(([path]) => path)).toEqual([
      '/recipes?q=rice+%26+peas&page=1',
      '/recipes?q=&page=2&max_minutes=30&kind=meal&nutrition=high_protein&nutrition=lower_calorie',
    ])
  })

  it('saves what someone likes, and nothing else from the answer', async () => {
    const calls = stub()
    await getTastes()
    await saveTastes({ likes: ['Italian'], avoid: ['Pork'], cuisines: ['Italian'] })
    expect(calls()).toEqual([['/me/tastes', undefined], ['/me/tastes', 'PUT']])
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ likes: ['Italian'], avoid: ['Pork'] })
  })

  it('reads and deletes', async () => {
    const calls = stub()
    await getRecipeHome()
    await getRecipe(7)
    await deleteRecipe(7)
    expect(calls()).toEqual([
      ['/recipes/home', undefined],
      ['/recipes/7', undefined],
      ['/recipes/7', 'DELETE'],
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

describe('signing in', () => {
  function answer(...statuses) {
    const fetchMock = vi.fn()
    statuses.forEach((status) => fetchMock.mockResolvedValueOnce(respond(status, status === 200 ? [] : { detail: 'no' })))
    vi.stubGlobal('fetch', fetchMock)
    return () => fetchMock.mock.calls.map(([, init]) => init.headers.Authorization)
  }

  it('sends the token with every call, also next to a body', async () => {
    const tokens = answer(200, 200)
    await listInventory()
    await saveRecipe({ name: 'A' })
    expect(tokens()).toEqual(['Bearer token-1', 'Bearer token-1'])
  })

  it('gets a new token once after a 401 and tries again', async () => {
    const tokens = answer(401, 200)
    refresh.mockResolvedValue('token-2')
    await expect(listInventory()).resolves.toEqual([])
    expect(tokens()).toEqual(['Bearer token-1', 'Bearer token-2'])
    expect(signOut).not.toHaveBeenCalled()
  })

  it('signs out after a second 401', async () => {
    const tokens = answer(401, 401)
    refresh.mockResolvedValue('token-2')
    await expect(listInventory()).rejects.toThrow('no')
    expect(tokens()).toHaveLength(2)
    expect(signOut).toHaveBeenCalledOnce()
  })

  it('signs out when there is no new token to get', async () => {
    const tokens = answer(401)
    refresh.mockResolvedValue(null)
    await expect(listInventory()).rejects.toThrow('no')
    expect(tokens()).toHaveLength(1)
    expect(signOut).toHaveBeenCalledOnce()
  })

  it('stays signed in when the servers are what is broken', async () => {
    answer(503)
    await expect(listInventory()).rejects.toThrow('no')

    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    await expect(listInventory()).rejects.toThrow("Can't reach Cheffy")

    answer(401)
    refresh.mockRejectedValue(new Error("Can't check your sign-in"))
    await expect(listInventory()).rejects.toThrow("Can't check your sign-in")

    getToken.mockRejectedValue(new Error("Can't check your sign-in"))
    await expect(listInventory()).rejects.toThrow("Can't check your sign-in")
    expect(signOut).not.toHaveBeenCalled()
  })

  it('leaves out the choice about bringing things unless one was made', async () => {
    const fetchMock = vi.fn().mockResolvedValue(respond(200, {}))
    vi.stubGlobal('fetch', fetchMock)
    await joinKitchen('ABC234')
    await joinKitchen('ABC234', false)
    expect(fetchMock.mock.calls.map(([, init]) => JSON.parse(init.body))).toEqual([
      { code: 'ABC234' }, { code: 'ABC234', bring_items: false },
    ])
  })

  it('says which week it is here', async () => {
    vi.useFakeTimers({ now: new Date(2026, 8, 13, 20) }) // Sunday evening
    const fetchMock = vi.fn().mockResolvedValue(respond(200, {}))
    vi.stubGlobal('fetch', fetchMock)
    await getMe()
    vi.useRealTimers()
    expect(fetchMock.mock.calls[0][0]).toMatch(/\/me\?this_week=2026-09-07$/)
  })

  it('says which kind of failure it was', async () => {
    answer(409)
    await expect(joinKitchen('ABC234')).rejects.toMatchObject({ status: 409 })
  })
})
