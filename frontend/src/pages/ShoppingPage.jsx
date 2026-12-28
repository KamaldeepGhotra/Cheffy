import { useEffect, useRef, useState } from 'react'
import { addShopping, buyShopping, deleteShoppingItem, getShopping, undoBuy } from '../api.js'
import AddBox from '../components/AddBox.jsx'
import { groceryLabel } from '../groceries.js'
import { lineKey, shoppingGroups } from '../shoppingList.js'
import { amountText } from '../units.js'
import './shopping.css'

// A lemon can stand in for lemon juice, so say what it is when the names differ.
function stockText(stock, name) {
  const amount = amountText(stock.quantity, stock.unit)
  return stock.name === name ? amount : `${amount} ${stock.name}`
}

function ShoppingRow({ line, note, ticked = false, onTick, onRemove }) {
  const name = groceryLabel(line.name)
  return (
    <li className="row grocery-row">
      <button type="button" className="grocery-check" role="checkbox" aria-checked={ticked} onClick={onTick}>
        <span className={ticked ? 'tick tick-on' : 'tick'} aria-hidden="true">{ticked ? '✓' : ''}</span>
        <span className="grocery-text">
          <span className="grocery-name">{name}</span>
          {note && <span className="muted grocery-for">{note}</span>}
          {!ticked && line.also_have?.length > 0 && (
            <span className="grocery-note">you have {line.also_have.map((s) => stockText(s, line.name)).join(', ')}</span>
          )}
        </span>
      </button>
      {line.quantity !== null && <span className="muted grocery-qty">{amountText(line.quantity, line.unit)}</span>}
      {onRemove && <button type="button" className="btn btn-ghost" onClick={onRemove} aria-label={`Remove ${name}`}>×</button>}
    </li>
  )
}

export default function ShoppingPage({ onOpenTab }) {
  const [list, setList] = useState(null)
  const [loadError, setLoadError] = useState(null)
  const [error, setError] = useState(null)
  // Lines ticked since this page opened, newest first: { key, line, bought }. `bought` is null while saving.
  const [done, setDone] = useState([])
  const [removing, setRemoving] = useState(() => new Set())
  // Goes up with every load, so a slow answer can't replace a newer one.
  const latest = useRef(0)
  const ticks = useRef(0)

  async function load() {
    latest.current += 1
    const request = latest.current
    setLoadError(null)
    try {
      const loaded = await getShopping()
      if (request === latest.current) setList(loaded)
    } catch (err) {
      if (request === latest.current) setLoadError(err.message)
    }
  }

  useEffect(() => {
    load()
  }, [])

  async function add(items) {
    setError(null)
    try {
      await addShopping(items)
      await load()
      return []
    } catch (err) {
      setError(err.message)
      return items
    }
  }

  // Moves at once and is saved behind it, so a slow connection in a shop doesn't slow ticking.
  async function tick(line) {
    ticks.current += 1
    const key = ticks.current
    setError(null)
    setDone((prev) => [{ key, line, bought: null }, ...prev])
    try {
      const bought = await buyShopping(line)
      await load()
      setDone((prev) => prev.map((one) => (one.key === key ? { ...one, bought } : one)))
    } catch (err) {
      setError(err.message)
      setDone((prev) => prev.filter((one) => one.key !== key))
      // Someone else may have ticked it off already.
      load()
    }
  }

  async function untick({ key, bought }) {
    if (!bought) return
    setError(null)
    setDone((prev) => prev.map((one) => (one.key === key ? { ...one, bought: null } : one)))
    try {
      await undoBuy(bought)
      await load()
      setDone((prev) => prev.filter((one) => one.key !== key))
    } catch (err) {
      setError(err.message)
      setDone((prev) => prev.map((one) => (one.key === key ? { ...one, bought } : one)))
    }
  }

  async function remove(line) {
    setError(null)
    setRemoving((prev) => new Set(prev).add(line.id))
    try {
      await deleteShoppingItem(line.id)
    } catch (err) {
      setError(err.message)
    }
    await load()
    setRemoving((prev) => new Set([...prev].filter((id) => id !== line.id)))
  }

  // Those still being saved are already shown as done.
  const saving = new Set(done.filter((one) => !one.bought).map((one) => lineKey(one.line)))
  const waiting = (line) => !saving.has(lineKey(line)) && !removing.has(line.id)
  const groups = list && shoppingGroups({ items: list.items.filter(waiting), plan: list.plan.filter(waiting) })

  return (
    <div>
      <h2>Shopping</h2>
      <AddBox label="Add to shopping" placeholder="Add anything" onAdd={add} />
      {error && <div className="banner-error" role="alert"><span>{error}</span></div>}
      {loadError && (
        <div className="banner-error">
          <span>{loadError}</span>
          <button type="button" className="btn" onClick={load}>Retry</button>
        </div>
      )}
      {list === null && !loadError && (
        <div className="loading" aria-label="Loading">
          <span className="skeleton" />
          <span className="skeleton" />
          <span className="skeleton" />
        </div>
      )}
      {groups?.length === 0 && (
        done.length > 0 ? <p className="empty">That's everything.</p> : (
          <div className="empty">
            <p>Nothing to buy. Type it above, or open a recipe and add what's missing.</p>
            <button type="button" className="btn" onClick={() => onOpenTab('recipes')}>See recipes</button>
          </div>
        )
      )}
      {groups?.map(({ title, lines, isPlan }) => (
        <section key={title}>
          <h3>{title}</h3>
          <ul>
            {lines.map((line) => (
              <ShoppingRow
                key={lineKey(line)}
                line={line}
                note={isPlan && `for ${line.recipes.join(', ')}`}
                onTick={() => tick(line)}
                onRemove={isPlan ? undefined : () => remove(line)}
              />
            ))}
          </ul>
        </section>
      ))}
      {done.length > 0 && (
        <section>
          <h3>Got it</h3>
          <p className="muted section-note">Food is in your groceries now. Tap to put something back.</p>
          <ul className="got-it">
            {done.map((one) => <ShoppingRow key={one.key} line={one.line} ticked onTick={() => untick(one)} />)}
          </ul>
        </section>
      )}
    </div>
  )
}
