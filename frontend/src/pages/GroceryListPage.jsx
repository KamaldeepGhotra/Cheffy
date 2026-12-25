import { useEffect, useRef, useState } from 'react'
import { addInventoryItem, getWeekGroceryList } from '../api.js'
import WeekNav from '../components/WeekNav.jsx'
import { startOfWeek, toISODate } from '../week.js'
import './grocery.css'

const HOUSEHOLD_ID = 'roommates'

function formatQuantity(quantity) {
  return Number.isInteger(quantity) ? quantity : Number(quantity.toFixed(2))
}

function lineKey(line) {
  return `${line.ingredient_id}-${line.unit}`
}

// A lemon can stand in for lemon juice, so say what it is when the names differ.
function stockText(stock, ingredientName) {
  const amount = `${formatQuantity(stock.quantity)} ${stock.unit}`
  return stock.name === ingredientName ? amount : `${amount} ${stock.name}`
}

function GroceryRow({ line, checked, busy, onBuy }) {
  return (
    <li className="row grocery-row">
      <button
        type="button"
        className="grocery-check"
        onClick={onBuy}
        disabled={busy || checked}
        aria-label={`Mark ${line.ingredient_name} as bought`}
      >
        <span className={checked ? 'tick tick-on' : 'tick'} aria-hidden="true">{checked ? '✓' : ''}</span>
        <span className="grocery-text">
          <span className="grocery-name">{line.ingredient_name}</span>
          {line.recipes.length > 0 && <span className="muted grocery-for">for {line.recipes.join(', ')}</span>}
          {!checked && line.also_have.length > 0 && (
            <span className="grocery-note">
              you have {line.also_have.map((s) => stockText(s, line.ingredient_name)).join(', ')}
            </span>
          )}
        </span>
      </button>
      {line.needed !== null && (
        <span className="muted grocery-qty">{formatQuantity(line.needed)} {line.unit}</span>
      )}
    </li>
  )
}

export default function GroceryListPage({ weekStart, onWeekChange }) {
  const [list, setList] = useState(null)
  const [loadError, setLoadError] = useState(null)
  const [actionError, setActionError] = useState(null)
  // Several lines can be saving at once; the week stays locked until all of them finish.
  const [busyKeys, setBusyKeys] = useState(() => new Set())
  const [buyingAll, setBuyingAll] = useState(false)
  const [showHave, setShowHave] = useState(false)
  const [showCheck, setShowCheck] = useState(false)

  const weekKey = toISODate(weekStart)
  // The week on screen now. A slow answer for a week already left must not land on this one.
  const shownWeek = useRef(weekKey)
  shownWeek.current = weekKey

  async function load() {
    setLoadError(null)
    try {
      const loaded = await getWeekGroceryList({
        householdId: HOUSEHOLD_ID,
        weekStart: weekKey,
        currentWeek: toISODate(startOfWeek(new Date())),
      })
      if (shownWeek.current === weekKey) setList(loaded)
    } catch (err) {
      if (shownWeek.current === weekKey) setLoadError(err.message)
    }
  }

  useEffect(() => {
    setList(null)
    setActionError(null)
    load()
  }, [weekKey])

  // Move the line across immediately; a failure puts it back, so a slow network still feels responsive.
  async function buy(line, group = 'need') {
    setActionError(null)
    setBusyKeys((prev) => new Set(prev).add(lineKey(line)))
    setList((prev) => ({
      ...prev,
      [group]: prev[group].filter((l) => lineKey(l) !== lineKey(line)),
      have: [...prev.have, line],
    }))
    try {
      await addInventoryItem({
        householdId: HOUSEHOLD_ID,
        ingredientName: line.ingredient_name,
        // "Parsley to serve" has no amount, so one of it goes into the kitchen.
        quantity: line.needed ?? 1,
        unit: line.unit ?? 'each',
      })
    } catch (err) {
      setList((prev) => ({
        ...prev,
        [group]: [line, ...prev[group]],
        have: prev.have.filter((l) => lineKey(l) !== lineKey(line)),
      }))
      setActionError({ message: err.message, retry: () => buy(line, group) })
    } finally {
      setBusyKeys((prev) => new Set([...prev].filter((key) => key !== lineKey(line))))
    }
  }

  async function buyEverything() {
    setBuyingAll(true)
    // Sequential on purpose: two rows for the same ingredient must merge in order, not race.
    for (const line of [...list.need]) {
      await buy(line)
    }
    setBuyingAll(false)
  }

  return (
    <div>
      <h2>Grocery List</h2>
      {/* Locked while checking things off, so a failed line can't be put back on another week. */}
      <fieldset className="week-lock" disabled={buyingAll || busyKeys.size > 0}>
        <WeekNav weekStart={weekStart} onChange={onWeekChange} />
      </fieldset>

      {loadError && (
        <div className="banner-error">
          <span>{loadError}</span>
          <button type="button" className="btn" onClick={load}>Retry</button>
        </div>
      )}
      {actionError && (
        <div className="banner-error">
          <span>{actionError.message}</span>
          <button type="button" className="btn" onClick={actionError.retry}>Retry</button>
        </div>
      )}

      {list === null && !loadError && (
        <ul aria-label="Loading">
          <li className="row"><span className="skeleton" /></li>
          <li className="row"><span className="skeleton" /></li>
          <li className="row"><span className="skeleton" /></li>
        </ul>
      )}

      {list && list.need.length === 0 && list.have.length === 0 && list.check.length === 0 && (
        <p className="empty">Nothing to buy for this week. Plan some meals on the Recipes tab.</p>
      )}

      {list && list.need.length > 0 && (
        <>
          <div className="section-head">
            <h3>Need to buy ({list.need.length})</h3>
            <button
              type="button"
              className="btn btn-primary"
              onClick={buyEverything}
              disabled={buyingAll || busyKeys.size > 0}
            >
              {buyingAll ? 'Adding…' : 'Bought everything'}
            </button>
          </div>
          <ul>
            {list.need.map((line) => (
              <GroceryRow
                key={lineKey(line)}
                line={line}
                checked={false}
                busy={busyKeys.has(lineKey(line))}
                onBuy={() => buy(line)}
              />
            ))}
          </ul>
        </>
      )}

      {list && list.need.length === 0 && (list.have.length > 0 || list.check.length > 0) && (
        <p className="empty">You have everything for these meals.</p>
      )}

      {list && list.check.length > 0 && (
        <>
          <div className="section-head">
            <h3>Check you have ({list.check.length})</h3>
            <button
              type="button"
              className="btn btn-ghost"
              aria-expanded={showCheck}
              onClick={() => setShowCheck(!showCheck)}
            >
              {showCheck ? 'Hide' : 'Show'}
            </button>
          </div>
          <p className="muted">Basics like salt and oil that aren't in your inventory.</p>
          {showCheck && (
            <ul>
              {list.check.map((line) => (
                <GroceryRow
                  key={lineKey(line)}
                  line={line}
                  checked={false}
                  busy={busyKeys.has(lineKey(line)) || buyingAll}
                  onBuy={() => buy(line, 'check')}
                />
              ))}
            </ul>
          )}
        </>
      )}

      {list && list.have.length > 0 && (
        <>
          <div className="section-head">
            <h3>Already have ({list.have.length})</h3>
            <button type="button" className="btn btn-ghost" onClick={() => setShowHave(!showHave)}>
              {showHave ? 'Hide' : 'Show'}
            </button>
          </div>
          {showHave && (
            <ul>
              {list.have.map((line) => (
                <GroceryRow key={lineKey(line)} line={line} checked busy={false} onBuy={() => {}} />
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  )
}
