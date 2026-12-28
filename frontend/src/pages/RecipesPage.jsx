import { useCallback, useEffect, useRef, useState } from 'react'
import { getRecipeHome, saveTastes, searchRecipes } from '../api.js'
import Meter from '../components/Meter.jsx'
import RecipeForm from '../components/RecipeForm.jsx'
import RecipeSheet from '../components/RecipeSheet.jsx'
import TastesSheet from '../components/TastesSheet.jsx'
import { cardMeta, matchText } from '../recipeText.js'
import './recipes.css'

const SEARCH_DELAY = 250
const NO_FILTERS = { quick: false, protein: false, light: false, kind: '' }
const KINDS = { '': 'All dishes', meal: 'Meals', side: 'Sides and sauces', bread: 'Breads', dessert: 'Desserts', drink: 'Drinks' }

const GROUPS = {
  for_you: { title: 'For you', first: 8 },
  shop: { title: 'Worth a small shop', first: 4 },
  different: { title: 'Something different', first: 4 },
  more: { title: 'All other recipes', first: Infinity },
}

function RecipeCard({ recipe, onOpen }) {
  return (
    <button type="button" className="card recipe-card" onClick={() => onOpen(recipe)}>
      <span className="recipe-head">
        <span className="recipe-title">{recipe.name}</span>
        <span className="recipe-percent" aria-label={`${recipe.percent}% match`}>{recipe.percent}%</span>
      </span>
      <Meter percent={recipe.percent} />
      <span className="recipe-missing">{matchText(recipe)}</span>
      <span className="recipe-meta">{cardMeta(recipe)}</span>
    </button>
  )
}

// A recipe, and behind a button the others for nearly the same dish.
function RecipeCell({ recipe, onOpen }) {
  const [expanded, setExpanded] = useState(false)
  const count = recipe.similar.length
  return (
    <div className="recipe-cell">
      <RecipeCard recipe={recipe} onOpen={onOpen} />
      {count > 0 && (
        <button type="button" className="btn btn-ghost" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
          {expanded ? 'Show fewer' : `${count} more like this`}
        </button>
      )}
      {expanded && recipe.similar.map((other) => <RecipeCard key={other.id} recipe={other} onOpen={onOpen} />)}
    </div>
  )
}

function Cards({ recipes, onOpen }) {
  return (
    <div className="recipe-list">
      {recipes.map((recipe) => <RecipeCell key={recipe.id} recipe={recipe} onOpen={onOpen} />)}
    </div>
  )
}

// Starts with a few so the next group is in reach, then loads the rest a page at a time.
function Group({ name, start, onOpen }) {
  const { title, first } = GROUPS[name]
  const [recipes, setRecipes] = useState(start.results)
  const [shown, setShown] = useState(first)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  async function more() {
    if (shown < recipes.length) {
      setShown(Infinity)
      return
    }
    setLoading(true)
    setError(null)
    try {
      const next = await searchRecipes({ q: '', kind: 'meal', group: name, page: page + 1 })
      setRecipes([...recipes, ...next.results])
      setPage(page + 1)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  if (start.total === 0) return null
  const visible = recipes.slice(0, shown)
  return (
    <section>
      <div className="section-head"><h3>{title} ({start.total})</h3></div>
      <Cards recipes={visible} onOpen={onOpen} />
      {error && <div className="banner-error"><span>{error}</span></div>}
      {visible.length < start.total && (
        <button type="button" className="btn show-all" onClick={more} disabled={loading}>
          {loading ? 'Loading…' : 'Show more'}
        </button>
      )}
    </section>
  )
}

function LoadingCards() {
  return (
    <div className="recipe-list" aria-label="Loading">
      {[0, 1, 2].map((key) => (
        <div key={key} className="card recipe-skeleton"><span className="skeleton" /><span className="skeleton" /></div>
      ))}
    </div>
  )
}

function Home({ home, onOpen, onAddGroceries }) {
  const { starter, mine } = home
  return (
    <>
      {starter.length > 0 && (
        <section>
          <div className="empty">
            <p>Add the groceries you have to see what you can cook right now.</p>
            <button type="button" className="btn btn-primary" onClick={onAddGroceries}>Add groceries</button>
          </div>
          <div className="section-head"><h3>A few to start with</h3></div>
          <Cards recipes={starter} onOpen={onOpen} />
        </section>
      )}
      {mine.length > 0 && (
        <section>
          <div className="section-head"><h3>Your own recipes ({mine.length})</h3></div>
          <Cards recipes={mine} onOpen={onOpen} />
        </section>
      )}
      {Object.keys(GROUPS).map((name) => <Group key={name} name={name} start={home[name]} onOpen={onOpen} />)}
    </>
  )
}

export default function RecipesPage({ onOpenTab }) {
  const [home, setHome] = useState(null)
  const [homeError, setHomeError] = useState(null)
  const [query, setQuery] = useState('')
  const [filters, setFilters] = useState(NO_FILTERS)
  // { results, total, page } for the search on screen, null until its first answer.
  const [found, setFound] = useState(null)
  const [searchError, setSearchError] = useState(null)
  const [loadingMore, setLoadingMore] = useState(false)
  const [open, setOpen] = useState(null)
  // The form on screen: {} to add a recipe, { recipe } to edit one.
  const [form, setForm] = useState(null)
  const [choosing, setChoosing] = useState(false)

  async function loadHome() {
    setHomeError(null)
    try {
      const loaded = await getRecipeHome()
      // The groups keep what they showed until they get a new key.
      setHome((prev) => ({ ...loaded, version: (prev?.version ?? 0) + 1 }))
      // Asked once, after the first groceries. An empty kitchen has something better to do first.
      if (!loaded.tastes_chosen && loaded.starter.length === 0) setChoosing(true)
    } catch (err) {
      setHomeError(err.message)
    }
  }

  useEffect(() => {
    loadHome()
  }, [])

  const text = query.trim()
  const searching = text !== '' || Object.values(filters).some(Boolean)
  // Goes up with every change to the search, so an answer to an older one can be recognised.
  const latestSearch = useRef(0)

  async function runSearch(page) {
    const search = latestSearch.current
    setSearchError(null)
    setLoadingMore(page > 1)
    try {
      const answer = await searchRecipes({
        q: text,
        maxMinutes: filters.quick ? 30 : undefined,
        nutrition: [filters.protein && 'high_protein', filters.light && 'lower_calorie'].filter(Boolean),
        kind: filters.kind,
        page,
      })
      if (search !== latestSearch.current) return
      setFound((prev) => ({
        ...answer,
        page,
        results: page > 1 && prev ? [...prev.results, ...answer.results] : answer.results,
      }))
    } catch (err) {
      if (search === latestSearch.current) setSearchError({ message: err.message, retry: () => runSearch(page) })
    } finally {
      if (search === latestSearch.current) setLoadingMore(false)
    }
  }

  useEffect(() => {
    latestSearch.current += 1
    setSearchError(null)
    if (!searching) {
      setFound(null)
      return undefined
    }
    const timer = setTimeout(() => runSearch(1), SEARCH_DELAY)
    return () => clearTimeout(timer)
  }, [text, filters])

  function toggle(name) {
    setFilters({ ...filters, [name]: !filters[name] })
  }

  // Cooking, saving or deleting a recipe can change every list, so both are read again.
  function refreshLists() {
    loadHome()
    if (searching) {
      latestSearch.current += 1
      runSearch(1)
    }
  }

  function saved(recipe) {
    setForm(null)
    setOpen(recipe)
    refreshLists()
  }

  function deleted() {
    setOpen(null)
    refreshLists()
  }

  function stopChoosing() {
    setChoosing(false)
    if (!home || home.tastes_chosen) return
    // Skipping is an answer too, so it isn't asked again. If this fails, it just is.
    setHome({ ...home, tastes_chosen: true })
    saveTastes({ likes: [], avoid: [] }).catch(() => {})
  }

  const closeSheet = useCallback(() => setOpen(null), [])

  const errors = [
    homeError && !searching && { message: homeError, retry: loadHome },
    searchError,
  ].filter(Boolean)

  return (
    <div>
      <div className="page-head">
        <h2>Recipes</h2>
        <span className="chips">
          <button type="button" className="btn" onClick={() => setChoosing(true)}>What I like</button>
          <button type="button" className="btn" onClick={() => setForm({})}>+ Add recipe</button>
        </span>
      </div>
      <div className="input-row search-row">
        <input
          type="search"
          placeholder="Search dishes or ingredients"
          aria-label="Search dishes or ingredients"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>
      <div className="filters" role="group" aria-label="Filters">
        <button type="button" className="chip" aria-pressed={filters.quick} onClick={() => toggle('quick')}>30 min or less</button>
        <button type="button" className="chip" aria-pressed={filters.protein} onClick={() => toggle('protein')}>High protein</button>
        <button type="button" className="chip" aria-pressed={filters.light} onClick={() => toggle('light')}>500 kcal or less</button>
        <select value={filters.kind} onChange={(e) => setFilters({ ...filters, kind: e.target.value })} aria-label="Kind of dish">
          {Object.entries(KINDS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </div>

      {errors.map((error) => (
        <div key={error.message} className="banner-error">
          <span>{error.message}</span>
          <button type="button" className="btn" onClick={error.retry}>Retry</button>
        </div>
      ))}

      {searching ? (
        <>
          {!found && !searchError && <LoadingCards />}
          {found && (
            <>
              <div className="section-head">
                <h3 role="status">{found.total === 1 ? '1 recipe' : `${found.total} recipes`}</h3>
              </div>
              {(filters.quick || filters.protein || filters.light) && (
                <p className="muted section-note">Recipes that don't give their time or nutrition are left out.</p>
              )}
              {found.total === 0 && <p className="empty">No recipes match. Try fewer words or filters.</p>}
              <Cards recipes={found.results} onOpen={setOpen} />
              {found.results.length < found.total && (
                <button type="button" className="btn show-all" onClick={() => runSearch(found.page + 1)} disabled={loadingMore}>
                  {loadingMore ? 'Loading…' : 'Show more'}
                </button>
              )}
            </>
          )}
        </>
      ) : (
        <>
          {!home && !homeError && <LoadingCards />}
          {home && <Home key={home.version} home={home} onOpen={setOpen} onAddGroceries={() => onOpenTab('groceries')} />}
        </>
      )}

      {open && (
        <RecipeSheet
          key={open.id}
          card={open}
          onEdit={(recipe) => {
            setOpen(null)
            setForm({ recipe })
          }}
          onDeleted={deleted}
          onCooked={refreshLists}
          onClose={closeSheet}
        />
      )}
      {choosing && (
        <TastesSheet
          onSaved={() => {
            setChoosing(false)
            refreshLists()
          }}
          first={!home?.tastes_chosen}
          onClose={stopChoosing}
        />
      )}
      {form && (
        <RecipeForm recipe={form.recipe} onSaved={saved} onClose={() => setForm(null)} />
      )}
    </div>
  )
}
