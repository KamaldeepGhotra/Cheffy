import { useEffect, useState } from 'react'
import { deleteRecipe, getRecipe } from '../api.js'
import Meter from './Meter.jsx'
import { cardMeta, matchText, nutritionText, shortText, stepTexts } from '../recipeText.js'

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
  const withStatus = (status) => recipe.ingredients.filter((item) => item.status === status)
  return (
    <>
      <p className="recipe-meta">{cardMeta(recipe)}</p>
      <p className="recipe-percent">{recipe.percent}% match</p>
      <Meter percent={recipe.percent} />
      <p className="muted">{matchText(recipe)}</p>
      <Ingredients title="Missing" items={withStatus('missing')} />
      <Ingredients title="You have" items={withStatus('have')} />
      <Ingredients title="Basics to check" items={withStatus('staple')} />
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

// `card` is what the list already knows, so the title shows while the rest loads.
export default function RecipeSheet({ card, planned, label, busy, disabled, onPlan, onUndo, onEdit, onDeleted, onClose }) {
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

  useEffect(() => {
    function onKey(e) {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div className="sheet-backdrop" onClick={onClose}>
      <div className="sheet" role="dialog" aria-modal="true" aria-label={card.name} onClick={(e) => e.stopPropagation()}>
        <div className="sheet-head">
          <h3>{card.name}</h3>
          <button type="button" className="btn btn-ghost" onClick={onClose} aria-label="Close">×</button>
        </div>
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
        {recipe && <Details recipe={recipe} />}
        <div className="recipe-actions">
          {planned ? (
            <>
              <span className="badge badge-success">Planned ✓</span>
              <button type="button" className="btn btn-ghost" onClick={onUndo} disabled={busy}>Undo</button>
            </>
          ) : (
            <button type="button" className="btn btn-primary" onClick={onPlan} disabled={busy || disabled}>
              {busy ? 'Planning…' : label}
            </button>
          )}
        </div>
        {recipe && <OwnerActions recipe={recipe} onEdit={onEdit} onDeleted={onDeleted} />}
      </div>
    </div>
  )
}
