import { arr, obj, str } from "@/lib/workspace"

export interface Lens {
  id: string
  label: string
  selectable: boolean
  note?: string
}

export const CONTRACT_LENSES: Lens[] = [
  { id: "technical-program-manager", label: "Technical Program Manager", selectable: true },
  { id: "technical-product-manager", label: "Technical Product Manager", selectable: true },
  { id: "forward-deployed-engineer", label: "Forward Deployed Engineer", selectable: false, note: "provisional — not selectable" },
]

export function lensesFrom(caps: unknown): Lens[] {
  const reported = arr(obj(caps).lenses)
    .map((l) => obj(l))
    .filter((l) => str(l.id))
    .map((l): Lens => {
      const id = str(l.id)
      const isFde = /forward|fde/i.test(id)
      // FDE stays display-only regardless of what the service reports (PRD D01).
      const selectable = !isFde && l.selectable === true
      return { id, label: str(l.label, id), selectable, note: selectable ? undefined : isFde ? "provisional — not selectable" : str(l.reason, "not available") }
    })
  if (reported.length === 0) return CONTRACT_LENSES
  if (!reported.some((l) => /forward|fde/i.test(l.id))) reported.push(CONTRACT_LENSES[2])
  return reported
}

export function lensLabel(id: string): string {
  return CONTRACT_LENSES.find((l) => l.id === id)?.label ?? id
}

export interface FeatureState {
  name: string
  on: boolean
  status: string
  reason?: string
}

export function featuresFrom(caps: unknown): FeatureState[] {
  const f = obj(obj(caps).features)
  return Object.entries(f).map(([name, v]) => {
    if (typeof v === "boolean") return { name, on: v, status: v ? "enabled" : "disabled" }
    const o = obj(v)
    const status = str(o.status, o.enabled === true ? "enabled" : "disabled")
    return { name, on: o.enabled === true || status === "enabled" || status === "available", status, reason: str(o.reason) || undefined }
  })
}

export function rendererFrom(caps: unknown): { available: boolean; reason: string } {
  const c = obj(caps)
  const r = obj(c.renderer)
  const state = str(r.state)
  if (state) {
    const reason = str(r.reason) || str(r.detail) || state.replace(/_/g, " ")
    return { available: state === "reachable", reason }
  }
  return { available: r.available === true, reason: str(r.reason, str(r.status, "not reported")) }
}

export function egressFrom(caps: unknown): boolean | undefined {
  const c = obj(caps)
  if (typeof c.egress_enabled === "boolean") return c.egress_enabled
  const e = obj(c.egress)
  return typeof e.enabled === "boolean" ? e.enabled : undefined
}
