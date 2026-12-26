// How much of a recipe is on hand. The number next to it says the same, so it is hidden from screen readers.
export default function Meter({ percent }) {
  return <span className="meter" aria-hidden="true"><span style={{ width: `${percent}%` }} /></span>
}
