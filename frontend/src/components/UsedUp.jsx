import { useState } from 'react'
import { markUsedUp } from '../api.js'
import { groceryLabel } from '../groceries.js'

// After cooking: the groceries it used without knowing how much is left. Undoing the meal brings them back.
export default function UsedUp({ entryId, items }) {
  const [gone, setGone] = useState([])
  const [error, setError] = useState(null)

  async function mark(id) {
    setError(null)
    setGone((prev) => [...prev, id])
    try {
      await markUsedUp(entryId, id)
    } catch (err) {
      setGone((prev) => prev.filter((other) => other !== id))
      setError(err.message)
    }
  }

  if (items.length === 0) return null
  return (
    <div className="used-up">
      <p>Is anything used up? Tap it to take it out of your groceries.</p>
      <div className="chips">
        {items.map(({ item_id: id, name }) => (
          <button key={id} type="button" className="chip" aria-pressed={gone.includes(id)} disabled={gone.includes(id)} onClick={() => mark(id)}>
            {groceryLabel(name)}
          </button>
        ))}
      </div>
      {error && <div className="banner-error" role="alert"><span>{error}</span></div>}
    </div>
  )
}
