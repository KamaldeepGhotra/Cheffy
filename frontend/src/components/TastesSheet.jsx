import { useEffect, useState } from 'react'
import { getTastes, saveTastes } from '../api.js'
import Sheet from './Sheet.jsx'

export default function TastesSheet({ first, onSaved, onClose }) {
  const [tastes, setTastes] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    getTastes().then(setTastes).catch((err) => setError(err.message))
  }, [])

  async function save() {
    setBusy(true)
    setError(null)
    try {
      await saveTastes(tastes)
      onSaved()
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  // `list` is the picks these names go into: likes or avoid.
  function choices(names, list) {
    const picked = tastes[list]
    return (
      <div className="chips">
        {names.map((name) => {
          const on = picked.includes(name)
          return (
            <button
              key={name}
              type="button"
              className="chip"
              aria-pressed={on}
              onClick={() => setTastes({ ...tastes, [list]: on ? picked.filter((other) => other !== name) : [...picked, name] })}
            >
              {name}
            </button>
          )
        })}
      </div>
    )
  }

  return (
    <Sheet title="What do you like to eat?" onClose={onClose}>
      <p className="muted">Pick as many as you want. These come first in your recipes. Only you see your picks.</p>
      {error && <div className="banner-error" role="alert"><span>{error}</span></div>}
      {tastes && (
        <>
          <h4>Cuisines</h4>
          {choices(tastes.cuisines, 'likes')}
          <h4>Dishes</h4>
          {choices(tastes.dishes, 'likes')}
          <h4>Leave out</h4>
          <p className="muted">This goes by ingredient names and can miss some. Don't rely on it for allergies.</p>
          {choices(tastes.avoidable, 'avoid')}
          <div className="sheet-actions">
            <div className="action-row">
              {first && <button type="button" className="btn" onClick={onClose}>Skip</button>}
              <button type="button" className="btn btn-primary" onClick={save} disabled={busy}>Show my recipes</button>
            </div>
          </div>
        </>
      )}
    </Sheet>
  )
}
