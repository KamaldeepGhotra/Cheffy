import { useRef, useState } from 'react'
import { changeBasic, changeSeasoning } from '../api.js'
import { ALL_SEASONINGS, groceryLabel } from '../groceries.js'
import Sheet from './Sheet.jsx'

const BASICS = {
  title: 'Your basics',
  help: 'Things you always have. They never count as missing, and everyone in your kitchen shares them.',
  save: changeBasic,
  another: true,
}
const SEASONINGS = {
  title: 'Your seasonings',
  help: 'Tap the ones you have. Recipes show which you lack and what to use instead.',
  save: changeSeasoning,
}

export default function BasicsSheet({ seasonings, items, onChange, onClose }) {
  const { title, help, save, another } = seasonings ? SEASONINGS : BASICS
  const [text, setText] = useState('')
  const [pending, setPending] = useState({}) // changes being saved, shown at once
  const [error, setError] = useState(null)
  const queue = useRef(Promise.resolve())
  const busy = Object.keys(pending).length > 0

  // One at a time and in order, so quick taps all count.
  function change(name, on) {
    setError(null)
    setPending((all) => ({ ...all, [name]: on }))
    queue.current = queue.current.then(async () => {
      try {
        onChange(await save(name, on))
        return true
      } catch (err) {
        setError(err.message)
        return false
      } finally {
        setPending(({ [name]: _, ...rest }) => rest)
      }
    })
    return queue.current
  }

  async function add(e) {
    e.preventDefault()
    if (!busy && text.trim() && await change(text.trim(), true)) setText('')
  }

  return (
    <Sheet title={title} onClose={onClose}>
      <p className="muted">{help}</p>
      {error && <div className="banner-error" role="alert"><span>{error}</span></div>}
      <div className="chips">
        {items.map(({ name, on: saved }) => ({ name, on: pending[name] ?? saved })).map(({ name, on }) => (
          <button key={name} type="button" className="chip" aria-pressed={on} onClick={() => change(name, !on)}>
            {name === ALL_SEASONINGS ? 'All of them' : groceryLabel(name)}
          </button>
        ))}
      </div>
      {another && <form className="input-row basics-add" onSubmit={add}>
        <input value={text} maxLength={50} placeholder="Add another" aria-label="Add another basic" onChange={(e) => setText(e.target.value)} />
        <button type="submit" className="btn" disabled={busy || !text.trim()}>Add</button>
      </form>}
    </Sheet>
  )
}
