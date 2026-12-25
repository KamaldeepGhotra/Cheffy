// Who is signed in, kept by Supabase's sign-in package. Nothing else talks to it.
import { AuthClient } from '@supabase/auth-js'
import { clearRecents } from './recents.js'

const SUPABASE_URL = import.meta.env.VITE_SUPABASE_URL
if (!SUPABASE_URL) throw new Error('Set VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY, see frontend/.env.example')

const UNREACHABLE = "Can't check your sign-in right now. Try again."

// Google sends people back with an error in the address when they cancel. Read before the
// client starts, which would otherwise try to make sense of it.
function takeSignInError() {
  const url = new URL(window.location.href)
  const inHash = new URLSearchParams(url.hash.slice(1))
  if (!url.searchParams.has('error') && !inHash.has('error')) return null
  for (const name of ['error', 'error_code', 'error_description']) url.searchParams.delete(name)
  if (inHash.has('error')) url.hash = ''
  window.history.replaceState(window.history.state, '', url.toString())
  return "Sign-in didn't finish. Try again."
}

export const signInError = takeSignInError()

const client = new AuthClient({
  url: `${SUPABASE_URL}/auth/v1`,
  headers: { apikey: import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY },
  storageKey: 'cheffy.session',
  flowType: 'pkce',
})

// Supabase being down or the network being gone, as opposed to a session that has ended.
function isOutage(error) {
  return error?.name === 'AuthRetryableFetchError'
}

function tokenFrom({ data, error }) {
  if (isOutage(error)) throw new Error(UNREACHABLE)
  return data.session?.access_token ?? null
}

export async function getToken() {
  return tokenFrom(await client.getSession())
}

export async function refresh() {
  return tokenFrom(await client.refreshSession())
}

export async function signInWithGoogle() {
  const { error } = await client.signInWithOAuth({
    provider: 'google',
    options: { redirectTo: window.location.origin },
  })
  if (error) throw new Error(UNREACHABLE)
}

export async function startDemo() {
  const { error } = await client.signInAnonymously()
  if (error) throw new Error(error.status === 429 ? 'Too many demos started from here. Try again later.' : "Couldn't start the demo. Try again.")
}

export async function signOut() {
  clearRecents()
  // Only this device. Works offline too.
  await client.signOut({ scope: 'local' })
}

// Calls back with { user } now and on every change: the user is null when signed out, and
// { problem } comes instead when Supabase can't be reached to find out. Returns a function to stop.
// The callback must not use the client or the API directly, only set state: it runs inside the client.
export function onSession(callback) {
  function check() {
    client.getSession().then(({ data, error }) => {
      callback(isOutage(error) ? { problem: UNREACHABLE } : { user: data.session?.user ?? null })
    })
  }
  const { data } = client.onAuthStateChange((event, session) => {
    // At the start, no session can also mean an old one that couldn't be renewed just now.
    if (event === 'INITIAL_SESSION' && !session) setTimeout(check, 0)
    else callback({ user: session?.user ?? null })
  })
  return () => data.subscription.unsubscribe()
}
