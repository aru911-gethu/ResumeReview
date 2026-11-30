import { begin, enter, initial, reject, replace, resolve, view, type ResourceState, type Ticket } from "../src/lib/resource-state"

type S = ResourceState<string, string>
const same = (actual: unknown, expected: unknown, what: string) => {
  if (JSON.stringify(actual) !== JSON.stringify(expected)) throw Error(`${what}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`)
}
const cases: [string, () => void][] = []
const it = (name: string, fn: () => void) => cases.push([name, fn])

let n = 0
const ticket = (path: string): Ticket => ({ path, seq: ++n })
const loaded = (path: string, data: string): S => { const t = ticket(path); return resolve(begin(initial<string, string>(path), t), t, data) }

it("initial loading follows path presence", () => {
  same(view(initial("A"), "A"), { data: undefined, error: undefined, loading: true }, "A")
  same(view(initial(null), null), { data: undefined, error: undefined, loading: false }, "null")
})

it("A to B render shows no A data before any effect runs", () => {
  const a = { ...loaded("A", "source-A"), error: "old-A-error" }
  same(view(a, "B"), { data: undefined, error: undefined, loading: true }, "render B over A state")
})

it("A to null render shows nothing and is not loading", () => {
  same(view(loaded("A", "source-A"), null), { data: undefined, error: undefined, loading: false }, "render null over A state")
  same(enter(loaded("A", "source-A"), null), initial(null), "entered null")
})

it("entering a new path resets data, error and in-flight ticket", () => {
  const a = begin(loaded("A", "source-A"), ticket("A"))
  same(enter(a, "B"), initial("B"), "entered B")
})

it("entering the same path keeps last-good data and in-flight ticket", () => {
  const a = begin(loaded("A", "source-A"), ticket("A"))
  same(enter(a, "A") === a, true, "identity")
})

it("overlap: A resolves after B is active and is ignored", () => {
  const ta = ticket("A"), tb = ticket("B")
  let s: S = begin(initial("A"), ta)
  s = begin(enter(s, "B"), tb)
  s = resolve(s, ta, "source-A")
  same(view(s, "B"), { data: undefined, error: undefined, loading: true }, "after late A")
  s = resolve(s, tb, "source-B")
  same(view(s, "B"), { data: "source-B", error: undefined, loading: false }, "after B")
})

it("overlap: B resolves first then late A is still ignored", () => {
  const ta = ticket("A"), tb = ticket("B")
  let s: S = begin(initial("A"), ta)
  s = begin(enter(s, "B"), tb)
  s = resolve(s, tb, "source-B")
  s = resolve(s, ta, "source-A")
  same(view(s, "B").data, "source-B", "B kept")
})

it("late A rejection does not put an error on B", () => {
  const ta = ticket("A"), tb = ticket("B")
  let s: S = begin(initial("A"), ta)
  s = begin(enter(s, "B"), tb)
  s = reject(s, ta, "A-403")
  same(view(s, "B"), { data: undefined, error: undefined, loading: true }, "B untouched")
})

it("rapid A to B to A: first A fetch is obsolete, only the newest A wins", () => {
  const a1 = ticket("A"), b = ticket("B"), a2 = ticket("A")
  let s: S = begin(initial("A"), a1)
  s = begin(enter(s, "B"), b)
  s = begin(enter(s, "A"), a2)
  s = resolve(s, a1, "A-old")
  s = resolve(s, b, "source-B")
  same(view(s, "A"), { data: undefined, error: undefined, loading: true }, "neither old A nor B")
  s = resolve(s, a2, "A-new")
  same(view(s, "A").data, "A-new", "newest A")
})

it("rapid A to B to A does not resurrect the first visit's A data", () => {
  let s: S = loaded("A", "A-first")
  s = enter(s, "B")
  s = enter(s, "A")
  same(view(s, "A").data, undefined, "no resurrected A")
})

it("same-path reload keeps last-good data while loading", () => {
  const s = begin(loaded("A", "source-A"), ticket("A"))
  same(view(s, "A"), { data: "source-A", error: undefined, loading: true }, "reloading")
})

it("same-path failure keeps last-good data and reports the error", () => {
  const t = ticket("A")
  const s = reject(begin(loaded("A", "source-A"), t), t, "HTTP 500")
  same(view(s, "A"), { data: "source-A", error: "HTTP 500", loading: false }, "failed reload")
})

it("same-path success after a failure clears the error", () => {
  const t1 = ticket("A"), t2 = ticket("A")
  let s = reject(begin(loaded("A", "v1"), t1), t1, "HTTP 500")
  s = resolve(begin(s, t2), t2, "v2")
  same(view(s, "A"), { data: "v2", error: undefined, loading: false }, "recovered")
})

it("overlapping same-path reloads: older response cannot overwrite newer", () => {
  const t1 = ticket("A"), t2 = ticket("A")
  let s = begin(begin(loaded("A", "v1"), t1), t2)
  s = resolve(s, t2, "v3")
  s = resolve(s, t1, "v2")
  same(view(s, "A").data, "v3", "newest kept")
})

it("replace applies only to its own path", () => {
  same(view(replace(loaded("A", "v1"), "A", "v2"), "A").data, "v2", "own path")
  const b = loaded("B", "source-B")
  same(replace(b, "A", "A-saved") === b, true, "A write response ignored on B")
  const nul = initial<string, string>(null)
  same(replace(nul, null, "x") === nul, true, "null path ignored")
})

it("replace supersedes an in-flight read so an older revision cannot overwrite the write", () => {
  const t = ticket("A")
  let s = begin(loaded("A", "rev1"), t)
  s = replace(s, "A", "rev2")
  same(view(s, "A").loading, false, "not loading after replace")
  s = resolve(s, t, "rev1-late")
  same(view(s, "A").data, "rev2", "write kept")
  same(view(reject(s, t, "late-err"), "A").error, undefined, "late error after write ignored")
})

it("replace keeps an existing error; later success clears it", () => {
  const t = ticket("A")
  let s = reject(begin(loaded("A", "v1"), t), t, "HTTP 500")
  s = replace(s, "A", "v2")
  same(view(s, "A"), { data: "v2", error: "HTTP 500", loading: false }, "error kept")
})

it("begin for a path that is no longer active is ignored", () => {
  const b = loaded("B", "source-B")
  same(begin(b, ticket("A")) === b, true, "stale reload ignored")
})

it("resolve with an unknown ticket on the right path is ignored", () => {
  const s = begin(loaded("A", "v1"), ticket("A"))
  same(resolve(s, { path: "A", seq: -1 }, "x") === s, true, "unknown seq")
})

it("a ticket matching the active seq but another path is ignored", () => {
  const t = ticket("B")
  const s = begin(loaded("B", "source-B"), t)
  same(resolve(s, { path: "A", seq: t.seq }, "source-A") === s, true, "path mismatch")
  same(reject(s, { path: "A", seq: t.seq }, "A-403") === s, true, "path mismatch error")
})

it("transitions do not mutate their input", () => {
  const t = ticket("A")
  const s = begin(loaded("A", "v1"), t)
  const snap = JSON.stringify(s)
  resolve(s, t, "v2"); reject(s, t, "e"); replace(s, "A", "v3"); enter(s, "B"); begin(s, ticket("A"))
  same(JSON.stringify(s), snap, "unchanged")
})

for (const [name, fn] of cases) {
  try { fn() } catch (e) { console.error(`FAIL ${name}: ${(e as Error).message}`); process.exit(1) }
}
console.log(`resource path state: ${cases.length} executable cases passed`)
