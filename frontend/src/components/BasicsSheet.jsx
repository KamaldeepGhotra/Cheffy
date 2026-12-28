import { useState } from 'react'
import { changeBasic } from '../api.js'
import { groceryLabel } from '../groceries.js'
import Sheet from './Sheet.jsx'

export default function BasicsSheet({ basics, onChange, onClose }) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(null) // the change being saved, shown at once
  const [error, setError] = useState(null)

  async function change(name, on) {
    setBusy({ name, on })
    setError(null)
    try {
      onChange(await changeBasic(name, on))
      return true
    } catch (err) {
      setError(err.message)
      return false
    } finally {
      setBusy(null)
    }
  }

  async function add(e) {
    e.preventDefault()
    if (!busy && text.trim() && await change(text.trim(), true)) setText('')
  }

  return (
    <Sheet title="Your basics" onClose={onClose}>
      <p className="muted">Things you always have. They never count as missing, and everyone in your kitchen shares them.</p>
      {error && <div className="banner-error" role="alert"><span>{error}</span></div>}
      <div className="chips">
        {basics.map(({ name, on }) => (
          <button key={name} type="button" className="chip" aria-pressed={busy?.name === name ? busy.on : on} onClick={() => !busy && change(name, !on)}>
            {groceryLabel(name)}
          </button>
        ))}
      </div>
      <form className="input-row basics-add" onSubmit={add}>
        <input value={text} maxLength={50} placeholder="Add another" aria-label="Add another basic" onChange={(e) => setText(e.target.value)} />
        <button type="submit" className="btn" disabled={busy !== null || !text.trim()}>Add</button>
      </form>
    </Sheet>
  )
}
