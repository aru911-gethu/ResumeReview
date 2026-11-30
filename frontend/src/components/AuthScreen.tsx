import { useState } from "react"
import { apiPost, ApiError } from "@/lib/api"
import type { User } from "@/lib/types"

export function AuthScreen({ onAuthed }: { onAuthed: (user: User) => void }) {
  const [username, setUsername] = useState("")
  const [password, setPassword] = useState("")
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)

  async function submit() {
    setBusy(true)
    setError("")
    try {
      const user = await apiPost<User>("/api/auth/login", { username, password })
      onAuthed(user)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="ws-auth">
      <div className="ws-auth-card">
        <p className="ws-eyebrow">Forge</p>
        <h1 className="ws-title">Sign in</h1>
        <p className="ws-lede">Your career and learning workspace. Local, private, and nothing is claimed on your behalf.</p>
        <form
          className="ws-form"
          onSubmit={(e) => {
            e.preventDefault()
            void submit()
          }}
        >
          <div className="ws-field">
            <label htmlFor="username" className="ws-label">Username</label>
            <input id="username" className="ws-input" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required />
          </div>
          <div className="ws-field">
            <label htmlFor="password" className="ws-label">Password</label>
            <input id="password" className="ws-input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
          </div>
          {error && (
            <p className="ws-notice ws-notice--error" role="alert">
              {error}
            </p>
          )}
          <button type="submit" className="ws-btn ws-btn--primary" disabled={busy || !username || !password}>
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </form>
        <div className="ws-auth-note">
          <p className="ws-label">No account yet?</p>
          <p className="ws-hint">
            Self-service sign-up is disabled. The workspace owner is created on the machine that runs the server, which prompts for the password in the terminal:
          </p>
          <pre className="ws-code">uv run forge bootstrap --username &lt;name&gt;</pre>
        </div>
      </div>
    </div>
  )
}
