import { useState } from 'react'
import { DEFAULT_UNIT, roundAmount } from '../units.js'

const COMMON = ['each', 'lb', 'oz', 'g', 'kg', 'cup', 'l', 'ml', 'can', 'bag', 'bunch', 'pack']
const STEPS = { g: 50, ml: 50 }

export default function AmountEditor({ item, busy, onSave, onCancel }) {
  const before = item.quantity === null ? '' : String(roundAmount(item.quantity))
  const [quantity, setQuantity] = useState(before)
  const [unit, setUnit] = useState(item.unit ?? DEFAULT_UNIT)
  const units = COMMON.includes(unit) ? COMMON : [unit, ...COMMON]
  const step = STEPS[unit] ?? 1

  function submit(e) {
    e.preventDefault()
    if (item.quantity === null) {
      onSave({ quantity: Number(quantity), unit })
      return
    }
    // Only what changed: the box shows a rounded amount, and saving that back would alter the stock.
    const fields = {}
    if (quantity !== before) fields.quantity = Number(quantity)
    if (unit !== item.unit) fields.unit = unit
    if (Object.keys(fields).length === 0) onCancel()
    else onSave(fields)
  }

  function move(by) {
    setQuantity(String(roundAmount(Number(quantity) + by)))
  }

  return (
    <form className="amount-editor" onSubmit={submit}>
      <div className="amount-stepper">
        <button type="button" className="btn" onClick={() => move(-step)} disabled={Number(quantity) <= step} aria-label="Less">−</button>
        <input type="number" min="0" step="any" inputMode="decimal" autoFocus value={quantity} onChange={(e) => setQuantity(e.target.value)} aria-label={`Amount of ${item.ingredient_name}`} />
        <button type="button" className="btn" onClick={() => move(step)} aria-label="More">+</button>
      </div>
      <div className="chips" role="group" aria-label="Unit">
        {units.map((name) => (
          <button key={name} type="button" className="chip" aria-pressed={unit === name} onClick={() => setUnit(name)}>
            {name === 'each' ? 'pieces' : name}
          </button>
        ))}
      </div>
      <div className="recipe-actions">
        <button type="submit" className="btn btn-primary" disabled={busy || !(Number(quantity) > 0)}>Save</button>
        {item.quantity !== null && (
          <button type="button" className="btn btn-ghost" onClick={() => onSave({ quantity: null })} disabled={busy}>Clear amount</button>
        )}
        <button type="button" className="btn btn-ghost" onClick={onCancel} disabled={busy}>Cancel</button>
      </div>
    </form>
  )
}
