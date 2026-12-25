import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { addMealPlanEntry, deleteMealPlanEntry, getMealPlan, getRecipeHome, searchRecipes } from '../api.js'
import RecipeForm from '../components/RecipeForm.jsx'
import RecipeSheet from '../components/RecipeSheet.jsx'
import WeekNav from '../components/WeekNav.jsx'
import { plannedEntry } from '../planState.js'
import { cardMeta, missingText } from '../recipeText.js'
import { planLabel, toISODate } from '../week.js'
import './recipes.css'

const HOUSEHOLD_ID = 'roommates'
const SEARCH_DELAY = 250
const NO_FILTERS = { quick: false, protein: false, light: false, kind: '' }
const KINDS = { '': 'All dishes', meal: 'Meals', side: 'Sides and sauces', bread: 'Breads', dessert: 'Desserts', drink: 'Drinks' }

// How many cards fit in VISIBLE_ROWS at the current width. The grid's column count comes from
// media queries, so it has to be read off the element rather than guessed from window size.
const VISIBLE_ROWS = 2

function useRowCapacity(gridRef, rows) {
  const [columns, setColumns] = useState(2)

  useLayoutEffect(() => {
    const el = gridRef.current
    if (!el) return undefined

    function measure() {
      const template = getComputedStyle(el).gridTemplateColumns
      const count = template.split(' ').filter(Boolean).length
      setColumns(count || 1)
    }

    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(el)
    return () => observer.disconnect()
  }, [gridRef])

  return columns * rows
}

function RecipeCard({ recipe, onOpen }) {
  const count = recipe.missing.length
  return (
    <button type="button" className="card recipe-card" onClick={() => onOpen(recipe)}>
      <span className={count === 0 ? 'badge badge-success' : 'badge badge-muted'}>
        {count === 0 ? 'Ready to cook' : `${count} to buy`}
      </span>
      <span className="recipe-title">{recipe.name}</span>
      {count > 0 && <span className="recipe-missing">{missingText(recipe.missing)}</span>}
      <span className="recipe-meta">{cardMeta(recipe)}</span>
    </button>
  )
}

function Section({ title, note, recipes, onOpen }) {
  const gridRef = useRef(null)
  const capacity = useRowCapacity(gridRef, VISIBLE_ROWS)
  const [expanded, setExpanded] = useState(false)
  return (
    <section>
      <div className="section-head"><h3>{title}</h3></div>
      {note && <p className="muted section-note">{note}</p>}
      <div className="recipe-list" ref={gridRef}>
        {(expanded ? recipes : recipes.slice(0, capacity)).map((recipe) => (
          <RecipeCard key={recipe.id} recipe={recipe} onOpen={onOpen} />
        ))}
      </div>
      {recipes.length > capacity && (
        <button type="button" className="btn btn-ghost show-all" onClick={() => setExpanded(!expanded)}>
          {expanded ? 'Show fewer' : `Show all (${recipes.length})`}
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

function Home({ home, onOpen }) {
  const { cook_now: cookNow, small_shop: smallShop, starter, mine } = home
  return (
    <>
      {starter.length > 0 && (
        <Section
          title="A few to start with"
          note="Add what you have on the Inventory tab to see what you can cook right now."
          recipes={starter}
          onOpen={onOpen}
        />
      )}
      {cookNow.length > 0 && (
        <Section title="Cook now" note="You have everything, apart from basics like salt and oil." recipes={cookNow} onOpen={onOpen} />
      )}
      {smallShop.length > 0 && (
        <Section title="Worth a small shop" note="One to three things missing." recipes={smallShop} onOpen={onOpen} />
      )}
      {starter.length + cookNow.length + smallShop.length === 0 && (
        <p className="empty">Nothing close to what's in your kitchen yet. Search above, or add more on the Inventory tab.</p>
      )}
      {mine.length > 0 && <Section title="Your recipes" recipes={mine} onOpen={onOpen} />}
    </>
  )
}

export default function RecipesPage({ weekStart, onWeekChange }) {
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
      setHome(await getRecipeHome(HOUSEHOLD_ID))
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
      const loaded = await getMealPlan(HOUSEHOLD_ID, weekKey)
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
        householdId: HOUSEHOLD_ID,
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
        householdId: HOUSEHOLD_ID,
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
      <WeekNav weekStart={weekStart} onChange={onWeekChange} />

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
              <div className="recipe-list">
                {found.results.map((recipe) => <RecipeCard key={recipe.id} recipe={recipe} onOpen={setOpen} />)}
              </div>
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
          {home && <Home home={home} onOpen={setOpen} />}
        </>
      )}

      {open && (
        <RecipeSheet
          key={open.id}
          householdId={HOUSEHOLD_ID}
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
        <RecipeForm householdId={HOUSEHOLD_ID} recipe={form.recipe} onSaved={saved} onClose={() => setForm(null)} />
      )}
    </div>
  )
}
