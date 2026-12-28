import { useEffect, useRef, useState } from 'react'
import { searchIngredients } from '../api.js'
import { groceryLabel, withSuggestion } from '../groceries.js'
import { parseInventoryItems } from '../parseInventoryInput.js'
import { amountText } from '../units.js'

// The box for typing things to add. Arrow keys move through the suggestions and Enter adds.
// `onAdd` returns the items it couldn't add, which go back in the box.
export default function AddBox({ label, placeholder, has = () => false, onAdd }) {
  const [text, setText] = useState('')
  const [suggestions, setSuggestions] = useState([])
  const [active, setActive] = useState(-1)
  const input = useRef(null)

  const parsed = parseInventoryItems(text)
  // Suggestions are for the name being typed, unless a comma just ended it.
  const typing = /[,\n]\s*$/.test(text) ? null : parsed.items.at(-1)
  const name = typing?.name ?? ''

  useEffect(() => {
    setActive(-1)
    if (name.length < 2) {
      setSuggestions([])
      return undefined
    }
    let cancelled = false
    searchIngredients(name)
      .then((found) => { if (!cancelled) setSuggestions(found) })
      .catch(() => { if (!cancelled) setSuggestions([]) })
    return () => { cancelled = true }
  }, [name])

  async function add(wanted) {
    setText('')
    setSuggestions([])
    // Stays in the box, so the next one can be typed right away.
    input.current.focus()
    const left = await onAdd(wanted)
    if (left.length > 0) setText(left.map((item) => item.raw).join(', '))
  }

  function submit(e) {
    e.preventDefault()
    if (parsed.items.length === 0 || parsed.invalid.length > 0) return
    add(active >= 0 ? withSuggestion(parsed.items, suggestions[active].name) : parsed.items)
  }

  function onKeyDown(e) {
    if (suggestions.length === 0) return
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      const count = suggestions.length + 1
      setActive(((active + 1 + (e.key === 'ArrowDown' ? 1 : -1) + count) % count) - 1)
    } else if (e.key === 'Escape') {
      setSuggestions([])
    }
  }

  return (
    <form className="add-box" onSubmit={submit}>
      <div className="input-row">
        <input
          ref={input}
          value={text}
          placeholder={placeholder}
          aria-label={label}
          role="combobox"
          aria-autocomplete="list"
          aria-expanded={suggestions.length > 0}
          aria-controls="suggestions"
          aria-activedescendant={active >= 0 ? `suggestion-${active}` : undefined}
          autoComplete="off"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKeyDown}
        />
        <button className="btn btn-primary" type="submit" disabled={parsed.items.length === 0 || parsed.invalid.length > 0}>Add</button>
      </div>
      {parsed.invalid.length > 0 && !typing && <p className="warn">Which food is “{parsed.invalid[0]}”?</p>}
      {suggestions.length > 0 && (
        <ul className="suggestions" id="suggestions" role="listbox" aria-label="Suggestions">
          {suggestions.map((s, index) => (
            <li
              key={s.id}
              id={`suggestion-${index}`}
              role="option"
              aria-selected={index === active}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => add(withSuggestion(parsed.items, s.name))}
            >
              <span>{groceryLabel(s.name)}</span>
              <span className="muted">
                {typing?.quantity ? amountText(typing.quantity, typing.unit) : has(s.id) && 'You have it'}
              </span>
            </li>
          ))}
        </ul>
      )}
    </form>
  )
}
