import { useEffect, useRef, useState } from 'react'
import {
  addMealPlanEntry,
  cookMealPlanEntry,
  deleteMealPlanEntry,
  getMealPlan,
  getRecipeHome,
  searchRecipes,
  uncookMealPlanEntry,
  updateMealPlanEntry,
} from '../api.js'
import UsedUp from '../components/UsedUp.jsx'
import WeekNav from '../components/WeekNav.jsx'
import { DAY_NAMES, dayOfWeek, formatDay, toISODate } from '../week.js'
import { plannedEntry } from '../planState.js'
import './plan.css'

function servingsLabel(count) {
  return `${count} ${count === 1 ? 'serving' : 'servings'}`
}

function Stepper({ entry, busy, onChange }) {
  const locked = busy || Boolean(entry.cooked_at)
  return (
    <span className="stepper" aria-label="Servings">
      <button type="button" onClick={() => onChange(entry.servings - 1)} disabled={locked || entry.servings <= 1} aria-label="One serving less">−</button>
      <span>{entry.servings}</span>
      <button type="button" onClick={() => onChange(entry.servings + 1)} disabled={locked} aria-label="One serving more">+</button>
    </span>
  )
}

function CookButton({ entry, busy, onCook, onUndo }) {
  if (!entry.cooked_at) {
    return <button type="button" className="chip" onClick={onCook} disabled={busy}>Cooked it</button>
  }
  return (
    <span className="cooked">
      <span className="badge badge-success">Cooked ✓</span>
      <button type="button" className="btn btn-ghost" onClick={onUndo} disabled={busy}>Undo</button>
    </span>
  )
}

export default function MealPlanPage({ me, weekStart, onWeekChange }) {
  const [entries, setEntries] = useState(null)
  const [loadError, setLoadError] = useState(null)
  const [actionError, setActionError] = useState(null)
  const [mine, setMine] = useState([])
  // Answers to the last recipe search in the add form, null while the box is empty.
  const [found, setFound] = useState(null)
  const [adding, setAdding] = useState(null)
  const [savingAdd, setSavingAdd] = useState(false)
  const [selectedId, setSelectedId] = useState(null)
  const [busyId, setBusyId] = useState(null)
  const [toCheck, setToCheck] = useState(null)

  const members = me.kitchen.members
  const shared = members.length > 1

  // Null when nobody has it. Someone who joined after this page loaded is only known by the meal.
  function assignee(entry) {
    return members.find((member) => member.id === entry.assigned_to_id)?.display_name ?? entry.assigned_to_name
  }

  function nextMember(entry) {
    return members[(members.findIndex((member) => member.id === entry.assigned_to_id) + 1) % members.length].id
  }

  const weekKey = toISODate(weekStart)
  // The week on screen now. A slow answer for a week already left must not land on this one.
  const shownWeek = useRef(weekKey)
  shownWeek.current = weekKey
  const planned = (entries ?? []).filter((e) => e.day == null)
  const selected = planned.find((e) => e.id === selectedId && !e.cooked_at) ?? null

  async function refresh() {
    setLoadError(null)
    try {
      const loaded = await getMealPlan(weekKey)
      if (shownWeek.current === weekKey) setEntries(loaded)
    } catch (err) {
      if (shownWeek.current === weekKey) setLoadError(err.message)
    }
  }

  useEffect(() => {
    getRecipeHome().then((home) => setMine(home.mine)).catch(() => setMine([]))
  }, [])

  const query = adding?.query.trim() ?? ''
  useEffect(() => {
    setFound(null)
    if (!query) return undefined
    let cancelled = false
    const timer = setTimeout(() => {
      searchRecipes({ q: query })
        .then(({ results }) => {
          if (cancelled) return
          setFound(results)
          chooseFrom(results)
        })
        .catch((err) => {
          if (!cancelled) setActionError(err.message)
        })
    }, 250)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [query])

  useEffect(() => {
    setEntries(null)
    setSelectedId(null)
    setAdding(null)
    setActionError(null)
    setToCheck(null)
    refresh()
  }, [weekKey])

  // entries is null while another week loads, so there may be nothing to replace.
  function replaceEntry(updated) {
    setEntries((prev) => prev && prev.map((e) => (e.id === updated.id ? updated : e)))
  }

  // Show the change at once and put the old entry back if the server refuses it.
  async function patch(entry, fields) {
    setActionError(null)
    setBusyId(entry.id)
    replaceEntry({ ...entry, ...fields })
    try {
      replaceEntry(await updateMealPlanEntry(entry.id, fields))
    } catch (err) {
      replaceEntry(entry)
      setActionError(err.message)
    } finally {
      setBusyId(null)
    }
  }

  function schedule(day) {
    if (!selected) return
    const entry = selected
    setSelectedId(null)
    patch(entry, { day, assigned_to_id: entry.assigned_to_id ?? me.id })
  }

  async function remove(entry) {
    setActionError(null)
    setBusyId(entry.id)
    try {
      await deleteMealPlanEntry(entry.id)
      setEntries((prev) => prev && prev.filter((e) => e.id !== entry.id))
      if (selectedId === entry.id) setSelectedId(null)
    } catch (err) {
      setActionError(err.message)
    } finally {
      setBusyId(null)
    }
  }

  async function cook(entry) {
    setActionError(null)
    setBusyId(entry.id)
    try {
      const { entry: updated, check } = await cookMealPlanEntry(entry.id)
      replaceEntry(updated)
      if (selectedId === entry.id) setSelectedId(null)
      if (shownWeek.current === weekKey) setToCheck({ entryId: entry.id, items: check })
    } catch (err) {
      setActionError(err.message)
    } finally {
      setBusyId(null)
    }
  }

  async function undoCook(entry) {
    setActionError(null)
    setBusyId(entry.id)
    try {
      replaceEntry(await uncookMealPlanEntry(entry.id))
      setToCheck(null)
    } catch (err) {
      setActionError(err.message)
    } finally {
      setBusyId(null)
    }
  }

  // Without a search, offer what is most likely: this week's planned recipes and your own.
  const suggested = [
    ...planned.filter((e) => !e.cooked_at).map((e) => ({ id: e.recipe_id, name: e.recipe_name, servings: e.servings })),
    ...mine,
  ].filter((recipe, index, all) => all.findIndex((r) => r.id === recipe.id) === index)
  const choices = found ?? (query ? [] : suggested)

  // Moving a planned meal keeps the portions already chosen for it.
  function defaultServings(recipe) {
    return (recipe && plannedMatch(recipe.id)?.servings) ?? recipe?.servings ?? 1
  }

  function chooseFrom(recipes) {
    setAdding((prev) => prev && { ...prev, recipeId: recipes[0]?.id ?? '', servings: defaultServings(recipes[0]) })
  }

  function startAdding(day) {
    setAdding({
      day,
      query: '',
      recipeId: suggested[0]?.id ?? '',
      assignedToId: me.id,
      servings: defaultServings(suggested[0]),
    })
  }

  function changeQuery(text) {
    setAdding({ ...adding, query: text })
    if (!text.trim()) chooseFrom(suggested)
  }

  function pickRecipe(recipeId) {
    const recipe = choices.find((r) => r.id === Number(recipeId))
    setAdding({ ...adding, recipeId, servings: defaultServings(recipe) })
  }

  // A recipe sitting in the tray is already an entry for this week. Adding it again would
  // make a second one, and the grocery list counts every entry — so move it instead.
  function plannedMatch(recipeId) {
    return plannedEntry(planned, Number(recipeId))
  }

  async function submitAdd(e) {
    e.preventDefault()
    if (!adding?.recipeId || savingAdd) return

    const existing = plannedMatch(adding.recipeId)
    if (existing) {
      const { day, assignedToId, servings } = adding
      setAdding(null)
      patch(existing, { day, assigned_to_id: assignedToId, servings: Number(servings) })
      return
    }

    setActionError(null)
    setSavingAdd(true)
    try {
      const created = await addMealPlanEntry({
        weekStart: weekKey,
        day: adding.day,
        recipeId: Number(adding.recipeId),
        servings: Number(adding.servings),
        assignedToId: adding.assignedToId,
      })
      if (shownWeek.current !== weekKey) return
      setEntries((prev) => [...(prev ?? []), created])
      setAdding(null)
    } catch (err) {
      setActionError(err.message)
    } finally {
      setSavingAdd(false)
    }
  }

  return (
    <div>
      <h2>Plan</h2>
      <WeekNav weekStart={weekStart} onChange={onWeekChange} />

      {loadError && (
        <div className="banner-error">
          <span>{loadError}</span>
          <button type="button" className="btn" onClick={refresh}>Retry</button>
        </div>
      )}
      {actionError && (
        <div className="banner-error">
          <span>{actionError}</span>
        </div>
      )}

      {toCheck?.items.length > 0 && (
        <div className="check-note" role="status">
          <UsedUp key={toCheck.entryId} entryId={toCheck.entryId} items={toCheck.items} />
          <button type="button" className="btn btn-ghost" onClick={() => setToCheck(null)}>Done</button>
        </div>
      )}

      <section className="tray">
        <h3>Planned, no day yet</h3>
        {entries === null && !loadError && (
          <div className="loading" aria-label="Loading">
            <span className="skeleton" />
            <span className="skeleton" />
          </div>
        )}
        {entries && planned.length === 0 && (
          <p className="empty">
            Nothing planned yet. The plan is optional: open a recipe to plan it for a day.
          </p>
        )}
        {planned.length > 0 && (
          <div className="tray-cards">
            {planned.map((entry) => (
              <div key={entry.id} className={`tray-card${entry.id === selectedId ? ' selected' : ''}`}>
                <button
                  type="button"
                  className="tray-select"
                  aria-pressed={entry.id === selectedId}
                  disabled={busyId === entry.id || Boolean(entry.cooked_at)}
                  onClick={() => setSelectedId(entry.id === selectedId ? null : entry.id)}
                >
                  <span className="tray-name">{entry.recipe_name}</span>
                  <span className="muted">
                    {servingsLabel(entry.servings)}{shared && assignee(entry) ? ` · ${assignee(entry)}` : ''}
                  </span>
                </button>
                <span className="entry-controls">
                  <Stepper entry={entry} busy={busyId === entry.id} onChange={(servings) => patch(entry, { servings })} />
                  <CookButton entry={entry} busy={busyId === entry.id} onCook={() => cook(entry)} onUndo={() => undoCook(entry)} />
                  <button type="button" className="btn btn-ghost" onClick={() => remove(entry)} disabled={busyId === entry.id} aria-label={`Remove ${entry.recipe_name}`}>×</button>
                </span>
              </div>
            ))}
          </div>
        )}
        {selected && <p className="hint muted">Tap a day below to schedule {selected.recipe_name}.</p>}
      </section>

      {DAY_NAMES.map((name, day) => {
        const dayEntries = (entries ?? []).filter((e) => e.day === day)
        return (
          <section key={day} className="day">
            <header>
              <span>{name} <span className="muted">{formatDay(dayOfWeek(weekStart, day))}</span></span>
              {selected ? (
                <button type="button" className="btn btn-primary" onClick={() => schedule(day)}>Schedule here</button>
              ) : (
                <button type="button" className="chip" onClick={() => startAdding(day)} disabled={entries === null}>+ add</button>
              )}
            </header>
            {dayEntries.length > 0 && (
              <ul>
                {dayEntries.map((entry) => (
                  <li key={entry.id} className="row entry">
                    <span className="entry-name">{entry.recipe_name}</span>
                    <span className="entry-controls">
                      {shared && (
                        <button
                          type="button"
                          className="chip"
                          onClick={() => patch(entry, { assigned_to_id: nextMember(entry) })}
                          disabled={busyId === entry.id}
                          aria-label={`Assigned to ${assignee(entry) ?? 'nobody'}, tap to change`}
                        >
                          {assignee(entry) ?? 'Anyone'}
                        </button>
                      )}
                      <Stepper entry={entry} busy={busyId === entry.id} onChange={(servings) => patch(entry, { servings })} />
                      <CookButton entry={entry} busy={busyId === entry.id} onCook={() => cook(entry)} onUndo={() => undoCook(entry)} />
                      <button type="button" className="btn btn-ghost" onClick={() => remove(entry)} disabled={busyId === entry.id} aria-label={`Remove ${entry.recipe_name}`}>×</button>
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {adding?.day === day && (
              <form className="add-entry" onSubmit={submitAdd}>
                <input
                  type="search"
                  className="add-search"
                  placeholder="Search recipes"
                  aria-label="Search recipes"
                  value={adding.query}
                  onChange={(e) => changeQuery(e.target.value)}
                />
                <select
                  value={adding.recipeId}
                  onChange={(e) => pickRecipe(e.target.value)}
                  disabled={choices.length === 0}
                  aria-label="Recipe"
                >
                  {choices.length === 0 && (
                    <option value="">{!query ? 'Search for a recipe' : found ? 'No recipes found' : 'Searching…'}</option>
                  )}
                  {choices.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
                </select>
                {shared && (
                  <select value={adding.assignedToId} onChange={(e) => setAdding({ ...adding, assignedToId: e.target.value })} aria-label="Who it's for">
                    {members.map((member) => <option key={member.id} value={member.id}>{member.display_name}</option>)}
                  </select>
                )}
                <input type="number" min="1" value={adding.servings} onChange={(e) => setAdding({ ...adding, servings: e.target.value })} aria-label="Servings" />
                <button className="btn btn-primary" type="submit" disabled={savingAdd || choices.length === 0}>
                  {savingAdd ? 'Adding…' : plannedMatch(adding.recipeId) ? 'Move it here' : 'Add'}
                </button>
                <button type="button" className="btn" onClick={() => setAdding(null)}>Cancel</button>
                {plannedMatch(adding.recipeId) && (
                  <p className="hint muted">Already planned this week — this moves it here instead of adding a second one.</p>
                )}
              </form>
            )}
          </section>
        )
      })}
    </div>
  )
}
