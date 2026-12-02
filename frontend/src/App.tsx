import { useEffect, useState } from "react"
import { apiPost } from "@/lib/api"
import type { User } from "@/lib/types"
import { useHashRoute } from "@/hooks/useHashRoute"
import { AuthScreen } from "@/components/AuthScreen"
import { Shell } from "@/components/workspace/Shell"
import { TodayPage } from "@/pages/workspace/TodayPage"
import { DiscoveryPage } from "@/pages/workspace/DiscoveryPage"
import { OpportunitiesPage } from "@/pages/workspace/OpportunitiesPage"
import { JobWorkspacePage } from "@/pages/workspace/JobWorkspacePage"
import { JobInboxPage } from "@/pages/workspace/JobInboxPage"
import { ResumeStudioPage } from "@/pages/workspace/ResumeStudioPage"
import { CareerEvidencePage } from "@/pages/workspace/CareerEvidencePage"
import { LearningStudioPage } from "@/pages/workspace/LearningStudioPage"
import { PracticePage } from "@/pages/workspace/PracticePage"
import { SettingsOpsPage } from "@/pages/workspace/SettingsOpsPage"
import { LegacyPage } from "@/pages/workspace/LegacyPage"
import { Toaster } from "@/components/ui/sonner"

export default function App() {
  const [user, setUser] = useState<User | null | undefined>(undefined)
  const route = useHashRoute()

  useEffect(() => {
    fetch("/api/auth/me", { credentials: "same-origin" })
      .then((res) => (res.ok ? res.json() : null))
      .then((u) => setUser(u))
      .catch(() => setUser(null))
  }, [])

  async function logout() {
    try {
      await apiPost("/api/auth/logout")
    } catch {
      /* local session clears regardless */
    }
    setUser(null)
  }

  if (user === undefined) {
    return (
      <p className="ws-boot" role="status">
        Loading workspace…
      </p>
    )
  }
  if (user === null) {
    return (
      <>
        <AuthScreen onAuthed={setUser} />
        <Toaster />
      </>
    )
  }

  // Remount per section only, so list selection and scroll survive moving between records.
  const key = route.section === "legacy" ? `legacy/${route.legacy}` : route.section
  return (
    <>
      <Shell route={route} user={user} onLogout={() => void logout()}>
        <div key={key} className="ws-page">
          {route.section === "today" && <TodayPage />}
          {/* Reserved IDs under opportunities: discovery, evaluate and (S2.2) inbox; any other ID is one job. */}
          {route.section === "opportunities" && (
            route.id === "discovery" ? <DiscoveryPage sub={route.sub} />
            : route.id === "inbox" ? <JobInboxPage sub={route.sub} />
            : !route.id || route.id === "evaluate" ? <OpportunitiesPage id={route.id} sub={route.sub} />
            : <JobWorkspacePage key={route.id} id={route.id} sub={route.sub} />)}
          {route.section === "resumes" && <ResumeStudioPage id={route.id} sub={route.sub} />}
          {route.section === "evidence" && <CareerEvidencePage id={route.id} />}
          {route.section === "learning" && <LearningStudioPage id={route.id} />}
          {route.section === "practice" && <PracticePage id={route.id} sub={route.sub} />}
          {route.section === "settings" && <SettingsOpsPage id={route.id} />}
          {route.section === "legacy" && <LegacyPage view={route.legacy ?? "jobs"} id={route.legacyId} user={user} />}
        </div>
      </Shell>
      <Toaster />
    </>
  )
}
