import { useEffect, useState } from 'react'
import InventoryPage from './pages/InventoryPage.jsx'
import RecipesPage from './pages/RecipesPage.jsx'
import GroceryListPage from './pages/GroceryListPage.jsx'
import MealPlanPage from './pages/MealPlanPage.jsx'
import SignInPage from './pages/SignInPage.jsx'
import JoinKitchen from './components/JoinKitchen.jsx'
import ProfileMenu from './components/ProfileMenu.jsx'
import { getMe } from './api.js'
import { clearInvite, pendingInvite } from './invite.js'
import { onSession, signInWithGoogle } from './session.js'
import { startOfWeek } from './week.js'

const TABS = {
  recipes: RecipesPage,
  inventory: InventoryPage,
  grocery: GroceryListPage,
  'meal plan': MealPlanPage,
}
const TAB_KEYS = Object.keys(TABS)
const WAKING_AFTER = 3000

function Starting({ error, onRetry }) {
  const [slow, setSlow] = useState(false)

  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), WAKING_AFTER)
    return () => clearTimeout(timer)
  }, [])

  return (
    <div className="app">
      <header className="bar app-header"><h1>Cheffy</h1></header>
      <main className="page">
        {error ? (
          <div className="banner-error" role="alert">
            <span>{error}</span>
            <button type="button" className="btn" onClick={onRetry}>Try again</button>
          </div>
        ) : (
          <div className="loading" aria-label="Loading">
            <span className="skeleton" />
            <span className="skeleton" />
            <span className="skeleton" />
            {slow && <p className="muted" role="status">Waking the server, this can take a minute.</p>}
          </div>
        )}
      </main>
    </div>
  )
}

function Kitchen({ me, email, onMe }) {
  const [tab, setTab] = useState('recipes')
  const [menuOpen, setMenuOpen] = useState(false)
  // null when not joining, { code } from a link, or {} to type one in.
  const [joining, setJoining] = useState(() => (pendingInvite() ? { code: pendingInvite() } : null))
  const [error, setError] = useState(null)
  // Shared, so planning, shopping and scheduling always mean the same week.
  const [weekStart, setWeekStart] = useState(() => startOfWeek(new Date()))
  const ActivePage = TABS[tab]

  function stopJoining() {
    clearInvite()
    setJoining(null)
  }

  return (
    <div className="app">
      {me.is_demo && (
        <div className="demo-banner">
          <span>Demo kitchen. Sign in to start your own.</span>
          <button type="button" className="btn" onClick={() => signInWithGoogle().catch((err) => setError(err.message))}>Sign in</button>
        </div>
      )}
      <header className="bar app-header">
        <h1>Cheffy</h1>
        <nav
          className="seg tabs"
          aria-label="Sections"
          style={{ '--seg-index': TAB_KEYS.indexOf(tab), '--seg-count': TAB_KEYS.length }}
        >
          <span className="seg-indicator" aria-hidden="true" />
          {TAB_KEYS.map((key) => (
            <button
              key={key}
              type="button"
              className="seg-item"
              aria-current={tab === key ? 'page' : undefined}
              onClick={() => setTab(key)}
            >
              {key}
            </button>
          ))}
        </nav>
        <button type="button" className="chip me" onClick={() => setMenuOpen(true)} aria-label="You and your kitchen">
          {[...me.display_name][0].toUpperCase()}
        </button>
      </header>
      <main className={`page${tab === 'recipes' ? ' page-wide' : ''}`}>
        {error && <div className="banner-error" role="alert"><span>{error}</span></div>}
        {/* A new kitchen is a new page: nothing loaded for the old one may stay on screen. */}
        <ActivePage key={me.kitchen.id} me={me} weekStart={weekStart} onWeekChange={setWeekStart} />
      </main>
      {menuOpen && (
        <ProfileMenu
          me={me}
          email={email}
          onChange={onMe}
          onJoin={() => {
            setMenuOpen(false)
            setJoining({})
          }}
          onClose={() => setMenuOpen(false)}
        />
      )}
      {joining && (
        <JoinKitchen
          isDemo={me.is_demo}
          invited={joining.code}
          onJoined={(joined) => {
            stopJoining()
            onMe(joined)
          }}
          onClose={stopJoining}
        />
      )}
    </div>
  )
}

function SignedIn({ user }) {
  const [me, setMe] = useState(null)
  const [error, setError] = useState(null)

  function load() {
    setError(null)
    getMe().then(setMe).catch((err) => setError(err.message))
  }
  useEffect(load, [])

  if (!me) return <Starting key={error} error={error} onRetry={load} />
  return <Kitchen me={me} email={user.email} onMe={setMe} />
}

export default function App() {
  // null until known, then { user } or { problem }.
  const [session, setSession] = useState(null)
  const [attempt, setAttempt] = useState(0)
  useEffect(() => onSession(setSession), [attempt])

  if (!session || session.problem) {
    return (
      <Starting
        error={session?.problem}
        onRetry={() => {
          setSession(null)
          setAttempt(attempt + 1)
        }}
      />
    )
  }
  if (!session.user) return <SignInPage invited={pendingInvite() !== null} />
  // Someone else signing in starts from nothing.
  return <SignedIn key={session.user.id} user={session.user} />
}
