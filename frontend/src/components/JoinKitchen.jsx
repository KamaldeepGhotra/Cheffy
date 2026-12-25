import { useEffect, useState } from 'react'
import { getInvite, getMe, joinKitchen } from '../api.js'
import { parseCode } from '../invite.js'
import { signInWithGoogle } from '../session.js'

function CodeStep({ onCode }) {
  const [text, setText] = useState('')
  const [error, setError] = useState(null)

  function submit(e) {
    e.preventDefault()
    const code = parseCode(text)
    if (code) onCode(code)
    else setError('A code has 6 letters and numbers, like ABC-234.')
  }

  return (
    <form className="recipe-form" onSubmit={submit}>
      <label>
        Code or link
        <input value={text} autoFocus autoCapitalize="characters" autoComplete="off" placeholder="ABC-234" onChange={(e) => setText(e.target.value)} />
      </label>
      {error && <div className="banner-error" role="alert"><span>{error}</span></div>}
      <div className="recipe-actions">
        <button type="submit" className="btn btn-primary" disabled={!text.trim()}>Continue</button>
      </div>
    </form>
  )
}

function DemoStep() {
  const [error, setError] = useState(null)
  return (
    <>
      <p>A demo kitchen can't join others. Sign in to join this one.</p>
      {error && <div className="banner-error" role="alert"><span>{error}</span></div>}
      <div className="recipe-actions">
        <button type="button" className="btn btn-primary" onClick={() => signInWithGoogle().catch((err) => setError(err.message))}>
          Continue with Google
        </button>
      </div>
    </>
  )
}

function Confirm({ code, onJoined, onClose }) {
  // { invite, me }, read together: what is asked depends on what the kitchen holds right now.
  const [state, setState] = useState(null)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)
  const [deleting, setDeleting] = useState(false)
  const [busy, setBusy] = useState(false)

  async function load() {
    setError(null)
    try {
      const [invite, me] = await Promise.all([getInvite(code), getMe()])
      setState({ invite, me })
    } catch (err) {
      setError(err)
    }
  }

  useEffect(() => {
    load()
  }, [code])

  async function join(bringItems) {
    setError(null)
    setNotice(null)
    setBusy(true)
    try {
      onJoined(await joinKitchen(code, bringItems))
    } catch (err) {
      if (err.status === 409) {
        setDeleting(false)
        setNotice('Something changed in your kitchen just now. Please choose again.')
        await load()
      } else {
        setError(err)
      }
      setBusy(false)
    }
  }

  if (error) {
    return (
      <>
        <div className="banner-error" role="alert"><span>{error.message}</span></div>
        <div className="recipe-actions">
          {error.status !== 404 && <button type="button" className="btn btn-primary" onClick={load}>Try again</button>}
          <button type="button" className="btn" onClick={onClose}>Close</button>
        </div>
      </>
    )
  }
  if (!state) return <div className="loading" aria-label="Loading"><span className="skeleton" /><span className="skeleton" /></div>

  const { invite, me } = state
  const cancel = <button type="button" className="btn btn-ghost" onClick={onClose} disabled={busy}>Cancel</button>
  if (me.kitchen.invite_code === code) {
    return (
      <>
        <p>You're already in this kitchen.</p>
        <div className="recipe-actions"><button type="button" className="btn btn-primary" onClick={onClose}>OK</button></div>
      </>
    )
  }

  const shared = me.kitchen.members.length > 1
  return (
    <>
      <p>
        <strong>{invite.kitchen_name}</strong>
        {invite.member_names.length > 0 && <span className="muted"> with {invite.member_names.join(', ')}</span>}
      </p>
      {notice && <p className="form-notice" role="status">{notice}</p>}
      {shared && (
        <>
          <p>You'll leave {me.kitchen.name}. Its things stay there.</p>
          <div className="recipe-actions">
            <button type="button" className="btn btn-primary" onClick={() => join()} disabled={busy}>{busy ? 'Joining…' : 'Join'}</button>
            {cancel}
          </div>
        </>
      )}
      {!shared && !me.kitchen.has_items && (
        <div className="recipe-actions">
          <button type="button" className="btn btn-primary" onClick={() => join()} disabled={busy}>{busy ? 'Joining…' : 'Join'}</button>
          {cancel}
        </div>
      )}
      {!shared && me.kitchen.has_items && !deleting && (
        <>
          <p>Bring your inventory, recipes and meal plan?</p>
          <div className="recipe-actions">
            <button type="button" className="btn btn-primary" onClick={() => join(true)} disabled={busy}>{busy ? 'Joining…' : 'Bring them'}</button>
            <button type="button" className="btn" onClick={() => setDeleting(true)} disabled={busy}>Don't bring them</button>
            {cancel}
          </div>
        </>
      )}
      {!shared && me.kitchen.has_items && deleting && (
        <>
          <p>Your inventory, recipes and meal plan will be deleted. This can't be undone.</p>
          <div className="recipe-actions">
            <button type="button" className="btn btn-danger" onClick={() => join(false)} disabled={busy}>{busy ? 'Joining…' : 'Delete and join'}</button>
            <button type="button" className="btn btn-ghost" onClick={() => setDeleting(false)} disabled={busy}>Go back</button>
          </div>
        </>
      )}
    </>
  )
}

// Joins the kitchen of `invited`, a code from a link, or of a code typed here.
export default function JoinKitchen({ isDemo, invited = null, onJoined, onClose }) {
  const [code, setCode] = useState(invited)
  return (
    <div className="sheet-backdrop">
      <div className="sheet" role="dialog" aria-modal="true" aria-label="Join a kitchen">
        <div className="sheet-head">
          <h3>Join a kitchen</h3>
          <button type="button" className="btn btn-ghost" onClick={onClose} aria-label="Close">×</button>
        </div>
        {isDemo && <DemoStep />}
        {!isDemo && !code && <CodeStep onCode={setCode} />}
        {!isDemo && code && <Confirm code={code} onJoined={onJoined} onClose={onClose} />}
      </div>
    </div>
  )
}
