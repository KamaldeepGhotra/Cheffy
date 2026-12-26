import { useCallback, useEffect, useRef, useState } from 'react'
import { addInventoryItem, deleteInventoryItem, getBasics, listInventory, searchIngredients, updateInventoryItem } from '../api.js'
import AmountEditor from '../components/AmountEditor.jsx'
import BasicsSheet from '../components/BasicsSheet.jsx'
import { AISLES, basicsText, groceryLabel, withSuggestion } from '../groceries.js'
import { parseInventoryItems } from '../parseInventoryInput.js'
import { amountText } from '../units.js'
import './groceries.css'

const byName = (a, b) => a.ingredient_name.localeCompare(b.ingredient_name) || a.id - b.id

// The box for typing groceries. Arrow keys move through the suggestions and Enter adds.
function AddBox({ items, onAdd }) {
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
          placeholder="1 lb chicken breast, eggs"
          aria-label="Add groceries"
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
                {typing?.quantity ? amountText(typing.quantity, typing.unit) : items.some((item) => item.ingredient_id === s.id) && 'You have it'}
              </span>
            </li>
          ))}
        </ul>
      )}
    </form>
  )
}

function Aisles({ items, pending, onToggle }) {
  const have = new Set(items.map((item) => item.ingredient_name))
  return Object.entries(AISLES).map(([aisle, names]) => (
    <section key={aisle}>
      <h3>{aisle}</h3>
      <div className="chips">
        {names.map((name) => (
          // Changes at once and is saved behind it, so a slow connection doesn't slow tapping.
          <button key={name} type="button" className="chip" aria-pressed={have.has(name) !== pending.has(name)} onClick={() => onToggle(name, have.has(name))}>
            {groceryLabel(name)}
          </button>
        ))}
      </div>
    </section>
  ))
}

function GroceryRow({ item, editing, busy, onEdit, onSave, onCancel, onRemove }) {
  const name = groceryLabel(item.ingredient_name)
  return (
    <li className="row grocery">
      <span>{name}</span>
      <span className="item-controls">
        <button type="button" className="amount" aria-expanded={editing} onClick={editing ? onCancel : onEdit}>
          {item.quantity === null ? 'Add amount' : amountText(item.quantity, item.unit)}
          <span className="visually-hidden"> for {name}</span>
        </button>
        <button type="button" className="btn btn-ghost" onClick={onRemove} aria-label={`Remove ${name}`}>×</button>
      </span>
      {editing && <AmountEditor item={item} busy={busy} onSave={onSave} onCancel={onCancel} />}
    </li>
  )
}

export default function GroceriesPage({ onOpenTab }) {
  const [items, setItems] = useState(null)
  const [loadError, setLoadError] = useState(null)
  const [error, setError] = useState(null)
  const [basics, setBasics] = useState(null)
  const [basicsOpen, setBasicsOpen] = useState(false)
  // Whether the kitchen was empty on arrival. Decides the order once, so nothing moves while tapping.
  const [isNew, setIsNew] = useState(false)
  const [pending, setPending] = useState(() => new Set())
  // What was added since this page opened, by id.
  const [added, setAdded] = useState(() => new Set())
  const [message, setMessage] = useState(null)
  const [removed, setRemoved] = useState([])
  const [editingId, setEditingId] = useState(null)
  const [saving, setSaving] = useState(false)

  async function refresh() {
    setLoadError(null)
    try {
      const loaded = await listInventory()
      setItems(loaded)
      return loaded
    } catch (err) {
      setLoadError(err.message)
      return null
    }
  }

  async function load() {
    const loaded = await refresh()
    if (loaded) setIsNew(loaded.length === 0)
  }

  useEffect(() => {
    load()
    // Only a line of help, so the page does without it if this fails.
    getBasics().then(setBasics).catch(() => {})
  }, [])

  async function addOne({ name, quantity, unit }) {
    const item = await addInventoryItem({ ingredientName: name, quantity, unit })
    setItems((prev) => [...prev.filter((other) => other.id !== item.id), item])
    setAdded((prev) => new Set(prev).add(item.id))
    return item
  }

  // Returns what couldn't be added, so it can go back in the box.
  async function addTyped(wanted) {
    setError(null)
    setRemoved([])
    const queue = [...wanted]
    const names = []
    try {
      while (queue.length > 0) {
        names.push(groceryLabel((await addOne(queue[0])).ingredient_name))
        queue.shift()
      }
    } catch (err) {
      setError(err.message)
    }
    setMessage(names.length ? `Added ${names.join(', ')}` : null)
    return queue
  }

  async function remove(gone) {
    setError(null)
    setMessage(null)
    try {
      await Promise.all(gone.map((item) => deleteInventoryItem(item.id)))
      setItems((prev) => prev.filter((item) => !gone.includes(item)))
      setAdded((prev) => new Set([...prev].filter((id) => !gone.some((item) => item.id === id))))
      setRemoved(gone)
    } catch (err) {
      setError(err.message)
      await refresh()
    }
  }

  async function undoRemove() {
    const back = removed
    setRemoved([])
    await addTyped(back.map((item) => ({ name: item.ingredient_name, quantity: item.quantity, unit: item.unit })))
  }

  async function toggle(name, have) {
    if (pending.has(name)) return
    setPending((prev) => new Set(prev).add(name))
    try {
      if (have) {
        await remove(items.filter((item) => item.ingredient_name === name))
      } else {
        setError(null)
        setMessage(null)
        setRemoved([])
        await addOne({ name, quantity: null, unit: null })
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setPending((prev) => new Set([...prev].filter((other) => other !== name)))
    }
  }

  async function saveAmount(itemId, fields) {
    setError(null)
    setSaving(true)
    try {
      await updateInventoryItem(itemId, fields)
      setEditingId(null)
      // Reload rather than patch the row: it may have merged into another one.
      await refresh()
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const closeBasics = useCallback(() => setBasicsOpen(false), [])

  const list = items?.length > 0 && (
    <section key="list">
      <h3>You have {items.length}</h3>
      <ul>
        {[...items].sort(byName).map((item) => (
          <GroceryRow
            key={item.id}
            item={item}
            editing={editingId === item.id}
            busy={saving}
            onEdit={() => setEditingId(item.id)}
            onSave={(fields) => saveAmount(item.id, fields)}
            onCancel={() => setEditingId(null)}
            onRemove={() => remove([item])}
          />
        ))}
      </ul>
    </section>
  )
  const aisles = items && <Aisles key="aisles" items={items} pending={pending} onToggle={toggle} />

  return (
    <div>
      <h2>{isNew ? 'What do you have?' : 'Groceries'}</h2>
      {isNew && <p className="muted">Tap what's in your kitchen, or type it. Amounts are optional.</p>}
      {items && <AddBox items={items} onAdd={addTyped} />}
      <p className="status" role="status">
        {message}
        {removed.length > 0 && (
          <>
            Removed {groceryLabel(removed[0].ingredient_name)}{' '}
            <button type="button" className="amount" onClick={undoRemove}>Undo</button>
          </>
        )}
      </p>
      {error && <div className="banner-error" role="alert"><span>{error}</span></div>}
      {loadError && (
        <div className="banner-error">
          <span>{loadError}</span>
          <button type="button" className="btn" onClick={load}>Retry</button>
        </div>
      )}
      {items === null && !loadError && (
        <div className="loading" aria-label="Loading">
          <span className="skeleton" />
          <span className="skeleton" />
          <span className="skeleton" />
        </div>
      )}
      {items && basics && (
        <p className="muted basics-line">
          {basicsText(basics)}{' '}
          <button type="button" className="amount" onClick={() => setBasicsOpen(true)}>Change</button>
        </p>
      )}
      {isNew ? [aisles, list] : [list, aisles]}
      {added.size > 0 && (
        <div className="added-bar">
          <button type="button" className="btn btn-primary" onClick={() => onOpenTab('recipes')}>{added.size} added. See recipes</button>
        </div>
      )}
      {basicsOpen && <BasicsSheet basics={basics} onChange={setBasics} onClose={closeBasics} />}
    </div>
  )
}
