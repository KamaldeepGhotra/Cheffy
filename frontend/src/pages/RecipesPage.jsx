import { useCallback, useEffect, useRef, useState } from 'react'
import { addMealPlanEntry, deleteMealPlanEntry, getMealPlan, getRecipeHome, searchRecipes } from '../api.js'
import Meter from '../components/Meter.jsx'
import RecipeForm from '../components/RecipeForm.jsx'
import RecipeSheet from '../components/RecipeSheet.jsx'
import { plannedEntry } from '../planState.js'
import { cardMeta, matchText } from '../recipeText.js'
import { planLabel, toISODate } from '../week.js'
import './recipes.css'

const SEARCH_DELAY = 250
const NO_FILTERS = { quick: false, protein: false, light: false, kind: '' }
const KINDS = { '': 'All dishes', meal: 'Meals', side: 'Sides and sauces', bread: 'Breads', dessert: 'Desserts', drink: 'Drinks' }

const GROUPS = {
  ready: { title: 'You have everything', first: 4 },
  near: { title: 'Nearly there', first: 4 },
  more: { title: 'More recipes', first: Infinity },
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

export default function RecipesPage({ weekStart, onOpenTab }) {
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
  // This week's meals from the server, null until loaded. "Planned" is always read from here.
  const [entries, setEntries] = useState(null)
  const [planError, setPlanError] = useState(null)
  const [actionError, setActionError] = useState(null)
  const [planningId, setPlanningId] = useState(null)

  const weekKey = toISODate(weekStart)
  // The week on screen now. A slow answer for a week already left must not land on this one.
  const shownWeek = useRef(weekKey)
  shownWeek.current = weekKey

  async function loadHome() {
    setHomeError(null)
    try {
      setHome(await getRecipeHome())
    } catch (err) {
      setHomeError(err.message)
    }
  }

  useEffect(() => {
    loadHome()
  }, [])

  async function loadPlan() {
    setPlanError(null)
    try {
      const loaded = await getMealPlan(weekKey)
      if (shownWeek.current === weekKey) setEntries(loaded)
    } catch (err) {
      if (shownWeek.current === weekKey) setPlanError(err.message)
    }
  }

  useEffect(() => {
    setEntries(null)
    loadPlan()
  }, [weekKey])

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

  async function plan(recipe) {
    setActionError(null)
    setPlanningId(recipe.id)
    try {
      const entry = await addMealPlanEntry({
        weekStart: weekKey,
        recipeId: recipe.id,
        servings: recipe.servings,
      })
      if (shownWeek.current === weekKey) setEntries((prev) => [...(prev ?? []), entry])
    } catch (err) {
      setActionError({ message: err.message, retry: () => plan(recipe) })
    } finally {
      setPlanningId(null)
    }
  }

  async function undoPlan(recipe) {
    const entry = plannedEntry(entries ?? [], recipe.id)
    if (!entry) return
    setActionError(null)
    setPlanningId(recipe.id)
    try {
      await deleteMealPlanEntry(entry.id)
      setEntries((prev) => prev && prev.filter((e) => e.id !== entry.id))
    } catch (err) {
      setActionError({ message: err.message, retry: () => undoPlan(recipe) })
    } finally {
      setPlanningId(null)
    }
  }

  // A saved or deleted recipe can change every list, so both are read again.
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

  const closeSheet = useCallback(() => setOpen(null), [])

  const errors = [
    homeError && !searching && { message: homeError, retry: loadHome },
    searchError,
    planError && { message: `Couldn't load this week's plan: ${planError}`, retry: loadPlan },
    actionError,
  ].filter(Boolean)

  return (
    <div>
      <div className="page-head">
        <h2>Recipes</h2>
        <button type="button" className="btn" onClick={() => setForm({})}>+ Add recipe</button>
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
          {home && <Home home={home} onOpen={setOpen} onAddGroceries={() => onOpenTab('groceries')} />}
        </>
      )}

      {open && (
        <RecipeSheet
          key={open.id}
          card={open}
          planned={plannedEntry(entries ?? [], open.id) !== null}
          label={planLabel(weekStart)}
          disabled={entries === null}
          busy={planningId === open.id}
          onPlan={() => plan(open)}
          onUndo={() => undoPlan(open)}
          onEdit={(recipe) => {
            setOpen(null)
            setForm({ recipe })
          }}
          onDeleted={deleted}
          onClose={closeSheet}
        />
      )}
      {form && (
        <RecipeForm recipe={form.recipe} onSaved={saved} onClose={() => setForm(null)} />
      )}
    </div>
  )
}
