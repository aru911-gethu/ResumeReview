import type { ReactNode } from "react"
import { href, legacyHref, type Route, type Section } from "@/hooks/useHashRoute"
import type { User } from "@/lib/types"

const NAV: { section: Section; label: string; hint: string }[] = [
  { section: "today", label: "Today", hint: "Next actions and health" },
  { section: "opportunities", label: "Opportunities", hint: "Roles, JDs, offline discovery" },
  { section: "resumes", label: "Resume Studio", hint: "Compare, preview, release" },
  { section: "evidence", label: "Career Evidence", hint: "Work facts and approvals" },
  { section: "learning", label: "Learning Studio", hint: "Sessions, sources, concepts" },
  { section: "practice", label: "Practice", hint: "Questions and bridge notes" },
  { section: "settings", label: "Settings", hint: "Providers, tasks, operations" },
]

export function Shell({ route, user, onLogout, children }: { route: Route; user: User; onLogout: () => void; children: ReactNode }) {
  return (
    <div className="ws-root">
      <a className="ws-skip" href="#ws-main" onClick={(e) => { e.preventDefault(); document.getElementById("ws-main")?.focus() }}>
        Skip to content
      </a>
      <aside className="ws-rail">
        <a href={href("today")} className="ws-mark">
          <span className="ws-mark-name">Forge</span>
          <span className="ws-mark-sub">career &amp; learning workspace</span>
        </a>
        <nav aria-label="Workspace" className="ws-nav">
          <ul>
            {NAV.map((n) => {
              const active = route.section === n.section
              return (
                <li key={n.section}>
                  <a href={href(n.section)} className="ws-nav-link" aria-current={active ? "page" : undefined}>
                    <span className="ws-nav-label">{n.label}</span>
                    <span className="ws-nav-hint">{n.hint}</span>
                  </a>
                </li>
              )
            })}
          </ul>
        </nav>
        <div className="ws-rail-foot">
          <a href={legacyHref("jobs")} className="ws-legacy-link" aria-current={route.section === "legacy" ? "page" : undefined}>
            Legacy utilities
          </a>
          <p className="ws-user">
            Signed in as <strong>{user.username}</strong>
          </p>
          <button type="button" className="ws-btn ws-btn--ghost" onClick={onLogout}>
            Log out
          </button>
        </div>
      </aside>
      <main id="ws-main" className="ws-main" tabIndex={-1}>
        {children}
      </main>
    </div>
  )
}
