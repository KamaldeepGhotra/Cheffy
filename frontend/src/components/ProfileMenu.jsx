import { useEffect, useState } from 'react'
import { getMe, leaveKitchen, renameKitchen, resetInviteCode, updateMe } from '../api.js'
import { formatCode, inviteLink } from '../invite.js'
import { signInWithGoogle, signOut } from '../session.js'

function EditableName({ value, label, onSave }) {
  const [text, setText] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await onSave(text.trim())
      setText(null)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  if (text === null) {
    return (
      <div className="menu-name">
        <strong>{value}</strong>
        <button type="button" className="btn btn-ghost" onClick={() => setText(value)} aria-label={`Edit ${label}`}>Edit</button>
      </div>
    )
  }
  return (
    <form onSubmit={submit}>
      <div className="input-row">
        <input value={text} maxLength={50} autoFocus aria-label={label} onChange={(e) => setText(e.target.value)} />
        <button type="submit" className="btn btn-primary" disabled={busy || !text.trim()}>Save</button>
        <button type="button" className="btn btn-ghost" onClick={() => setText(null)} disabled={busy}>Cancel</button>
      </div>
      {error && <div className="banner-error" role="alert"><span>{error}</span></div>}
    </form>
  )
}

function Copyable({ label, value }) {
  const [copied, setCopied] = useState(false)

  async function copy() {
    try {
      await navigator.clipboard.writeText(value)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      // Not allowed here. The text is on screen and selects with one tap.
    }
  }

  return (
    <div className="copy-row">
      <input readOnly value={value} aria-label={label} onFocus={(e) => e.target.select()} />
      <button type="button" className="btn" onClick={copy} aria-label={`Copy ${label.toLowerCase()}`}>{copied ? 'Copied' : 'Copy'}</button>
    </div>
  )
}

function Invite({ code, act, busy }) {
  return (
    <div className="menu-panel">
      <p>Send this link to share your kitchen. Anyone with it can join, and see and change everything in it.</p>
      <Copyable label="Invite link" value={inviteLink(code)} />
      <Copyable label="Invite code" value={formatCode(code)} />
      <button type="button" className="btn btn-ghost" onClick={() => act(resetInviteCode)} disabled={busy}>
        Make a new code and stop this one
      </button>
    </div>
  )
}

export default function ProfileMenu({ me, email, onChange, onJoin, onClose }) {
  const [panel, setPanel] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const { kitchen } = me
  const shared = kitchen.members.length > 1

  useEffect(() => {
    // Someone may have joined since the app was opened.
    getMe().then(onChange).catch(() => {})
    function onKey(e) {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // Runs a change that answers with the new state of things. Says whether it worked.
  async function act(change) {
    setError(null)
    setBusy(true)
    try {
      onChange(await change())
      return true
    } catch (err) {
      setError(err.message)
      return false
    } finally {
      setBusy(false)
    }
  }

  function toggle(name) {
    setPanel(panel === name ? null : name)
  }

  return (
    <div className="sheet-backdrop" onClick={onClose}>
      <div className="sheet menu" role="dialog" aria-modal="true" aria-label="You and your kitchen" onClick={(e) => e.stopPropagation()}>
        <div className="sheet-head">
          <h3>You and your kitchen</h3>
          <button type="button" className="btn btn-ghost" onClick={onClose} aria-label="Close">×</button>
        </div>
        {error && <div className="banner-error" role="alert"><span>{error}</span></div>}
        {me.is_demo ? (
          <>
            <p><strong>{me.display_name}</strong></p>
            <button type="button" className="btn btn-primary" onClick={() => signInWithGoogle().catch((err) => setError(err.message))}>Sign in</button>
          </>
        ) : (
          <>
            <EditableName value={me.display_name} label="your name" onSave={async (name) => onChange(await updateMe(name))} />
            {email && <p className="muted">{email}</p>}
            <hr />
            <EditableName value={kitchen.name} label="kitchen name" onSave={async (name) => onChange(await renameKitchen(name))} />
            {shared && <p className="muted">{kitchen.members.map((member) => member.display_name).join(', ')}</p>}
            <button type="button" className="btn" aria-expanded={panel === 'invite'} onClick={() => toggle('invite')}>Invite someone</button>
            {panel === 'invite' && <Invite code={kitchen.invite_code} act={act} busy={busy} />}
            <button type="button" className="btn" onClick={onJoin}>Join with a code</button>
            {shared && <button type="button" className="btn" aria-expanded={panel === 'leave'} onClick={() => toggle('leave')}>Leave kitchen</button>}
            {shared && panel === 'leave' && (
              <div className="menu-panel">
                <p>You'll start a new empty kitchen. Everything here stays, including recipes you added.</p>
                <div className="recipe-actions">
                  <button type="button" className="btn btn-danger" onClick={async () => { if (await act(leaveKitchen)) onClose() }} disabled={busy}>
                    {busy ? 'Leaving…' : 'Leave'}
                  </button>
                  <button type="button" className="btn btn-ghost" onClick={() => setPanel(null)} disabled={busy}>Stay</button>
                </div>
              </div>
            )}
            <hr />
            <button type="button" className="btn btn-ghost" onClick={signOut}>Sign out</button>
          </>
        )}
      </div>
    </div>
  )
}
