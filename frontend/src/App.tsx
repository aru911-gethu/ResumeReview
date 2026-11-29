import { useEffect, useState } from "react"
import { apiPost } from "@/lib/api"
import type { User } from "@/lib/types"
import { useHashRoute } from "@/hooks/useHashRoute"
import { TopBar } from "@/components/TopBar"
import { AuthScreen } from "@/components/AuthScreen"
import { JobsPage } from "@/pages/JobsPage"
import { JobPage } from "@/pages/JobPage"
import { ReviewsPage } from "@/pages/ReviewsPage"
import { ReviewDetailPage } from "@/pages/ReviewDetailPage"
import { GraphPage } from "@/pages/GraphPage"
import { UpskillPage } from "@/pages/UpskillPage"
import { ProfilePage } from "@/pages/ProfilePage"
import { WorkgraphPage } from "@/pages/WorkgraphPage"
import { SettingsPage } from "@/pages/SettingsPage"
import { Toaster } from "@/components/ui/sonner"

export default function App() {
  const [user, setUser] = useState<User | null | undefined>(undefined)
  const route = useHashRoute()

  useEffect(() => {
    fetch("/api/auth/me")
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
    return <div className="grid min-h-screen place-items-center text-muted-foreground">Loading…</div>
  }
  if (user === null) {
    return (
      <>
        <AuthScreen onAuthed={setUser} />
        <Toaster />
      </>
    )
  }

  return (
    <>
      <TopBar user={user} onLogout={() => void logout()} />
      <main className="mx-auto max-w-5xl px-4 py-8">
        {route.name === "jobs" && <JobsPage />}
        {route.name === "job" && route.id != null && <JobPage id={route.id} />}
        {route.name === "reviews" && <ReviewsPage />}
        {route.name === "review" && route.reviewId && <ReviewDetailPage id={route.reviewId} />}
        {route.name === "graph" && <GraphPage />}
        {route.name === "upskill" && <UpskillPage />}
        {route.name === "profile" && <ProfilePage />}
        {route.name === "workgraph" && <WorkgraphPage />}
        {route.name === "settings" && <SettingsPage user={user} />}
      </main>
      <Toaster />
    </>
  )
}
