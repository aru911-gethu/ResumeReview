import { useEffect, useState } from "react"
import { apiGet, apiPost } from "@/lib/api"
import type { Settings, User } from "@/lib/types"
import { Card } from "@/components/ui/card"
import { Label } from "@/components/ui/label"
import { Input } from "@/components/ui/input"
import { Button } from "@/components/ui/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { toast } from "sonner"

export function SettingsPage({ user }: { user: User }) {
  const [settings, setSettings] = useState<Settings | null>(null)
  const [backend, setBackend] = useState("api")
  const [model, setModel] = useState("")
  const [key, setKey] = useState("")
  const [busy, setBusy] = useState(false)

  async function load() {
    const s = await apiGet<Settings>("/api/settings")
    setSettings(s)
    setBackend(s.backend)
    setModel(s.model)
  }
  useEffect(() => {
    void load()
  }, [])

  if (!settings) return <p className="text-sm text-muted-foreground">Loading…</p>

  async function save() {
    setBusy(true)
    try {
      const body: Record<string, string> = { backend, model }
      if (key.trim()) body.api_key = key.trim()
      const updated = await apiPost<Settings>("/api/settings", body)
      setSettings(updated)
      setKey("")
      toast.success("Settings saved")
    } catch (err) {
      toast.error(String(err))
    } finally {
      setBusy(false)
    }
  }

  const isAdmin = user.role === "admin"

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold tracking-tight">Settings</h1>

      <Card className="max-w-lg space-y-5 p-5">
        <div className="rounded-md bg-muted px-3 py-2 text-sm text-muted-foreground">
          Backend: <b>{settings.backend}</b> · Model: <b>{settings.model}</b> · Key set:{" "}
          <b>{settings.has_key ? "yes" : "no"}</b>
        </div>

        <div className="space-y-1.5">
          <Label>Backend</Label>
          <Select value={backend} onValueChange={(v) => setBackend(v ?? "api")}>
            <SelectTrigger>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="api">api (your own key)</SelectItem>
              {isAdmin && <SelectItem value="subscription">subscription (Claude CLI)</SelectItem>}
            </SelectContent>
          </Select>
          {!isAdmin && (
            <p className="text-xs text-muted-foreground">
              The subscription backend is admin-only; bring your own API key below.
            </p>
          )}
        </div>

        <div className="space-y-1.5">
          <Label>Model</Label>
          <Select value={model} onValueChange={(v) => v && setModel(v)}>
            <SelectTrigger>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {settings.models.map((m) => (
                <SelectItem key={m} value={m}>
                  {m}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="apikey">Anthropic API key</Label>
          <Input
            id="apikey"
            type="password"
            autoComplete="off"
            placeholder={settings.has_key ? "•••••• (set — paste to replace)" : "sk-ant-…"}
            value={key}
            onChange={(e) => setKey(e.target.value)}
          />
          <p className="text-xs text-muted-foreground">Stored encrypted; never shown back.</p>
        </div>

        <Button onClick={() => void save()} disabled={busy}>
          {busy ? "Saving…" : "Save"}
        </Button>
      </Card>
    </div>
  )
}
