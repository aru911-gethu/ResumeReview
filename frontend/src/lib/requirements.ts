export type RequirementKind = "must" | "nice" | "other"

/** A requirement kind as stored; anything else (including older requirements without one) reads as "other". */
export function asKind(v: unknown): RequirementKind {
  return v === "must" || v === "nice" ? v : "other"
}
