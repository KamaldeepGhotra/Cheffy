import { useEffect, useState } from 'react'
import { wakeServer } from '../api.js'
import { signInError, signInWithGoogle, startDemo } from '../session.js'

export default function SignInPage({ invited }) {
  const [error, setError] = useState(signInError)
  const [busy, setBusy] = useState(false)

  // Starts a sleeping server while the person is still reading.
  useEffect(wakeServer, [])

  async function start(how) {
    setError(null)
    setBusy(true)
    try {
      await how()
    } catch (err) {
      setError(err.message)
    } finally {
      // Also after success: pressing Back from Google can bring this page back as it was.
      setBusy(false)
    }
  }

  return (
    <main className="sign-in">
      <h1>Cheffy</h1>
      <p>Plan meals around what's already in your kitchen.</p>
      {invited && <p>Sign in to join the kitchen you were invited to.</p>}
      {error && <div className="banner-error" role="alert"><span>{error}</span></div>}
      <div className="gate">
        <button type="button" className="btn btn-primary" onClick={() => start(signInWithGoogle)} disabled={busy}>
          Continue with Google
        </button>
        {!invited && (
          <button type="button" className="btn" onClick={() => start(startDemo)} disabled={busy}>Try the demo</button>
        )}
      </div>
    </main>
  )
}
