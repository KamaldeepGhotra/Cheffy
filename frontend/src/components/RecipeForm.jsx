import { useEffect, useState } from 'react'
import { previewRecipe, saveRecipe, updateRecipe } from '../api.js'
import { KINDS } from '../recipeText.js'
import { EMPTY_FIELDS, fromDraft, fromRecipe, lines, problem, readingText, toLink, toPayload } from '../recipeForm.js'

const READ_DELAY = 400

// How each ingredient line will be understood, so a misreading is caught before it is saved.
function Readings({ text, known }) {
  const [readings, setReadings] = useState([])
  // Lines the recipe already had keep the reading they were saved with.
  const fresh = lines(text).filter((line) => !known.includes(line)).slice(0, 100)
  const key = fresh.join('\n')

  useEffect(() => {
    if (!key) {
      setReadings([])
      return undefined
    }
    let cancelled = false
    const timer = setTimeout(() => {
      previewRecipe({ ingredients: key.split('\n') })
        .then((draft) => { if (!cancelled) setReadings(draft.ingredients) })
        // Only a hint: saving reads the lines again.
        .catch(() => { if (!cancelled) setReadings([]) })
    }, READ_DELAY)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [key])

  const unclear = readings.filter((line) => line.unclear)
  if (readings.length === 0) return null
  return (
    <div className="readings">
      {unclear.length > 0 && (
        <div className="readings-unclear" role="status">
          <strong>Check {unclear.length === 1 ? 'this line' : 'these lines'}</strong>
          <ul>{unclear.map((line, index) => <li key={index}>{line.text} <span className="muted">({readingText(line)})</span></li>)}</ul>
        </div>
      )}
      <details>
        <summary>How these were read</summary>
        <ul>{readings.map((line, index) => <li key={index}>{readingText(line)}</li>)}</ul>
      </details>
    </div>
  )
}

function LinkStep({ onRead, onType, onFail }) {
  const [link, setLink] = useState('')
  const [reading, setReading] = useState(false)

  async function submit(e) {
    e.preventDefault()
    if (reading || !link.trim()) return
    setReading(true)
    try {
      onRead(await previewRecipe({ url: toLink(link) }))
    } catch (err) {
      onFail(err.message)
    }
  }

  return (
    <form className="recipe-form" onSubmit={submit}>
      <label>
        Link to a recipe
        <input
          type="text"
          inputMode="url"
          autoCapitalize="none"
          autoFocus
          placeholder="https://"
          value={link}
          onChange={(e) => setLink(e.target.value)}
        />
      </label>
      <div className="recipe-actions">
        <button type="submit" className="btn btn-primary" disabled={reading || !link.trim()}>
          {reading ? 'Reading…' : 'Read it'}
        </button>
        <button type="button" className="btn" onClick={onType} disabled={reading}>Type it in</button>
      </div>
    </form>
  )
}

// Adds a recipe, or edits `recipe` when one is given.
export default function RecipeForm({ householdId, recipe = null, onSaved, onClose }) {
  const [draft, setDraft] = useState(null)
  // null while asking for a link.
  const [fields, setFields] = useState(recipe && fromRecipe(recipe))
  const [notice, setNotice] = useState(null)
  const [error, setError] = useState(null)
  const [saving, setSaving] = useState(false)

  function change(name) {
    return (e) => setFields({ ...fields, [name]: e.target.value })
  }

  async function submit(e) {
    e.preventDefault()
    if (saving) return
    const toFix = problem(fields)
    setError(toFix)
    if (toFix) return
    setSaving(true)
    try {
      const payload = toPayload(householdId, fields, draft)
      onSaved(await (recipe ? updateRecipe(recipe.id, payload) : saveRecipe(payload)))
    } catch (err) {
      setError(err.message)
      setSaving(false)
    }
  }

  const title = recipe ? (recipe.mine ? 'Edit recipe' : 'Edit your own copy') : 'Add a recipe'
  return (
    // No closing by tapping outside or Escape here: that would throw away what was typed.
    <div className="sheet-backdrop">
      <div className="sheet" role="dialog" aria-modal="true" aria-label={title}>
        <div className="sheet-head">
          <h3>{title}</h3>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={saving}>Cancel</button>
        </div>
        {notice && <p className="form-notice" role="status">{notice}</p>}
        {!fields && (
          <LinkStep
            onRead={(read) => {
              setDraft(read)
              setFields(fromDraft(read))
              setNotice(read.servings === null ? "Check this before saving. The page didn't say how many it serves." : 'Check this before saving.')
            }}
            onFail={(message) => {
              setFields(EMPTY_FIELDS)
              setNotice(`${message}. You can type it in instead.`.replace('..', '.'))
            }}
            onType={() => setFields(EMPTY_FIELDS)}
          />
        )}
        {fields && (
          <form className="recipe-form" onSubmit={submit} noValidate>
            <label>
              Name
              <input value={fields.name} maxLength={200} onChange={change('name')} />
            </label>
            <div className="form-row">
              <label>
                Serves
                <input
                  type="number"
                  min="1"
                  max="100"
                  className={fields.servings === '' && draft ? 'needs-attention' : undefined}
                  value={fields.servings}
                  onChange={change('servings')}
                />
              </label>
              <label>
                Minutes
                <input type="number" min="1" placeholder="optional" value={fields.minutes} onChange={change('minutes')} />
              </label>
              <label>
                Kind
                <select value={fields.kind} onChange={change('kind')}>
                  {Object.entries(KINDS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
              </label>
            </div>
            <label>
              Ingredients, one per line
              <textarea rows="8" placeholder={'2 cups rice\n1 onion'} value={fields.ingredients} onChange={change('ingredients')} />
            </label>
            <Readings text={fields.ingredients} known={recipe ? recipe.ingredients.map((item) => item.raw_text) : []} />
            <label>
              Steps, one per line
              <textarea rows="8" value={fields.steps} onChange={change('steps')} />
            </label>
            {error && <div className="banner-error" role="alert"><span>{error}</span></div>}
            <div className="recipe-actions">
              <button type="submit" className="btn btn-primary" disabled={saving}>{saving ? 'Saving…' : 'Save'}</button>
            </div>
          </form>
        )}
      </div>
    </div>
  )
}
