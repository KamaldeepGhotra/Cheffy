import { formatDay, shiftWeeks } from '../week.js'
import './week-nav.css'

export default function WeekNav({ weekStart, onChange }) {
  return (
    <div className="week-nav">
      <button type="button" className="btn btn-ghost" onClick={() => onChange(shiftWeeks(weekStart, -1))} aria-label="Previous week">‹</button>
      <span className="week-name">Week of {formatDay(weekStart)}</span>
      <button type="button" className="btn btn-ghost" onClick={() => onChange(shiftWeeks(weekStart, 1))} aria-label="Next week">›</button>
    </div>
  )
}
