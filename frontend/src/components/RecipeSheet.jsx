import { useEffect, useState } from 'react'
import {
  addMealPlanEntry,
  addMissingToShopping,
  cookRecipe,
  deleteMealPlanEntry,
  deleteRecipe,
  getRecipe,
  uncookMealPlanEntry,
} from '../api.js'
import Meter from './Meter.jsx'
import Sheet from './Sheet.jsx'
import UsedUp from './UsedUp.jsx'
import { cardMeta, matchText, nutritionText, shortText, stepTexts } from '../recipeText.js'
import { nextDays } from '../week.js'

const LICENCE_URL = 'https://creativecommons.org/licenses/by-sa/4.0/'

function Ingredients({ title, items }) {
  if (items.length === 0) return null
  return (
    <>
      <h4>{title}</h4>
      <ul>
        {items.map((item, index) => (
          <li key={index} className="row">
            <span>
              {item.raw_text}
              {shortText(item) && <span className="related">{shortText(item)}</span>}
              {item.related.length > 0 && <span className="related">you have {item.related.join(', ')}</span>}
            </span>
          </li>
        ))}
      </ul>
    </>
  )
}

const MARKS = { have: ['✓', 'You have'], missing: ['✗', 'Missing'] }

function Seasoning({ items }) {
  if (items.length === 0) return null
  return (
    <>
      <h4>Seasoning</h4>
      <ul>
        {items.map(({ raw_text: text, status, swap }, index) => (
          <li key={index} className="row">
            <span>
              {MARKS[status] && <span role="img" aria-label={MARKS[status][1]}>{MARKS[status][0]} </span>}
              {text}
              {swap && <span className="related">use {swap} instead</span>}
            </span>
          </li>
        ))}
      </ul>
    </>
  )
}

function Source({ recipe }) {
  if (!recipe.source_url) return null
  return (
    <p className="recipe-meta">
      From <a href={recipe.source_url} target="_blank" rel="noopener noreferrer">{recipe.source_name}</a>
      {recipe.source_name === 'Wikibooks' && (
        <>, <a href={LICENCE_URL} target="_blank" rel="noopener noreferrer">CC BY-SA 4.0</a>, adapted</>
      )}
    </p>
  )
}

function Details({ recipe }) {
  const nutrition = nutritionText(recipe)
  const withStatus = (status) => recipe.ingredients.filter((item) => !item.seasoning && item.status === status)
  return (
    <>
      <p className="recipe-meta">{cardMeta(recipe)}</p>
      <p className="recipe-percent">{recipe.percent}% match</p>
      <Meter percent={recipe.percent} />
      <p className="muted">{matchText(recipe)}</p>
      <Ingredients title="Missing" items={withStatus('missing')} />
      <Ingredients title="You have" items={withStatus('have')} />
      <Seasoning items={recipe.ingredients.filter((item) => item.seasoning)} />
      <Ingredients title="Basics" items={withStatus('basic')} />
      <h4>How to make it</h4>
      <ol className="recipe-steps">
        {stepTexts(recipe.steps).map((step, index) => <li key={index}>{step}</li>)}
      </ol>
      <h4>Nutrition</h4>
      <p className="recipe-meta">
        {nutrition ? `${nutrition} per serving, estimated` : 'Not enough detail for nutrition.'}
      </p>
      <Source recipe={recipe} />
    </>
  )
}

// Deleting asks once more, in place.
function OwnerActions({ recipe, onEdit, onDeleted }) {
  const [asking, setAsking] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [error, setError] = useState(null)

  async function remove() {
    setError(null)
    setDeleting(true)
    try {
      await deleteRecipe(recipe.id)
      onDeleted()
    } catch (err) {
      setError(err.message)
      setAsking(false)
      setDeleting(false)
    }
  }

  return (
    <>
      {error && <div className="banner-error" role="alert"><span>{error}</span></div>}
      <div className="recipe-actions">
        {asking ? (
          <>
            <span>Delete this recipe for good?</span>
            <button type="button" className="btn" onClick={remove} disabled={deleting}>{deleting ? 'Deleting…' : 'Delete'}</button>
            <button type="button" className="btn btn-ghost" onClick={() => setAsking(false)} disabled={deleting}>Keep it</button>
          </>
        ) : (
          <>
            <button type="button" className="btn btn-ghost" onClick={() => onEdit(recipe)}>
              {recipe.mine ? 'Edit' : 'Edit a copy'}
            </button>
            {recipe.mine && <button type="button" className="btn btn-ghost" onClick={() => setAsking(true)}>Delete</button>}
          </>
        )}
      </div>
    </>
  )
}

// Cook now, or plan it for one of the next days. Each can be taken back.
function Actions({ recipe, onCooked }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [choosing, setChoosing] = useState(false)
  // What cooking or planning answered, null before and after undoing it.
  const [cooked, setCooked] = useState(null)
  const [planned, setPlanned] = useState(null)
  const [listed, setListed] = useState(false)
  const toBuy = recipe.missing.length + recipe.missing_seasonings.length

  async function act(change) {
    setError(null)
    setBusy(true)
    try {
      await change()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const cook = () => act(async () => {
    const [today] = nextDays()
    setCooked(await cookRecipe({ recipeId: recipe.id, ...today }))
    onCooked()
  })
  const undoCook = () => act(async () => {
    await uncookMealPlanEntry(cooked.entry.id, !cooked.planned)
    setCooked(null)
    onCooked()
  })
  const plan = ({ label, ...when }) => act(async () => {
    const entry = await addMealPlanEntry({ ...when, recipeId: recipe.id, servings: recipe.servings })
    setPlanned({ id: entry.id, label })
    setChoosing(false)
  })
  const shop = () => act(async () => {
    await addMissingToShopping(recipe.id)
    setListed(true)
  })
  const undoPlan = () => act(async () => {
    await deleteMealPlanEntry(planned.id)
    setPlanned(null)
  })

  return (
    <div className="sheet-actions">
      {error && <div className="banner-error" role="alert"><span>{error}</span></div>}
      {cooked ? (
        <>
          <div className="action-row" role="status">
            <span className="badge badge-success">Cooked ✓</span>
            <span className="muted">Your groceries are up to date.</span>
            <button type="button" className="btn btn-ghost" onClick={undoCook} disabled={busy}>Undo</button>
          </div>
          <UsedUp entryId={cooked.entry.id} items={cooked.check} />
        </>
      ) : (
        <>
          <div className="action-row">
            <button type="button" className="btn btn-primary" onClick={cook} disabled={busy}>Cook this</button>
            {toBuy > 0 && (
              <button type="button" className="btn btn-secondary" onClick={shop} disabled={busy || listed}>
                {listed ? 'On your list ✓' : `Add ${toBuy} to shopping`}
              </button>
            )}
          </div>
          {planned ? (
            <div className="action-row" role="status">
              <span className="badge badge-success">Planned for {planned.label.replace('Today', 'today')} ✓</span>
              <button type="button" className="btn btn-ghost" onClick={undoPlan} disabled={busy}>Undo</button>
            </div>
          ) : (
            <button type="button" className="btn btn-ghost" aria-expanded={choosing} onClick={() => setChoosing(!choosing)}>Plan for a day</button>
          )}
          {choosing && (
            <div className="chips">
              {nextDays().map((day) => (
                <button key={day.label} type="button" className="chip" onClick={() => plan(day)} disabled={busy}>{day.label}</button>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  )
}

// `card` is what the list already knows, so the title shows while the rest loads.
export default function RecipeSheet({ card, onEdit, onDeleted, onCooked, onClose }) {
  const [recipe, setRecipe] = useState(null)
  const [error, setError] = useState(null)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let cancelled = false
    setError(null)
    getRecipe(card.id)
      .then((loaded) => { if (!cancelled) setRecipe(loaded) })
      .catch((err) => { if (!cancelled) setError(err.message) })
    return () => { cancelled = true }
  }, [card.id, attempt])

  return (
    <Sheet title={card.name} onClose={onClose}>
      {error && (
        <div className="banner-error">
          <span>{error}</span>
          <button type="button" className="btn" onClick={() => setAttempt(attempt + 1)}>Retry</button>
        </div>
      )}
      {!recipe && !error && (
        <div className="loading" aria-label="Loading">
          <span className="skeleton" />
          <span className="skeleton" />
          <span className="skeleton" />
        </div>
      )}
      {recipe && (
        <>
          <Details recipe={recipe} />
          <OwnerActions recipe={recipe} onEdit={onEdit} onDeleted={onDeleted} />
          <Actions recipe={recipe} onCooked={onCooked} />
        </>
      )}
    </Sheet>
  )
}
