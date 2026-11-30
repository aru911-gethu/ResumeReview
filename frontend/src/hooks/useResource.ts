import { useCallback, useEffect, useRef, useState } from "react"
import { ws, WsError } from "@/lib/workspace"
import * as rs from "@/lib/resource-state"

export interface Resource<T> {
  data: T | undefined
  error: WsError | undefined
  loading: boolean
  reload: () => Promise<void>
  replace: (next: T) => void
}

type State<T> = rs.ResourceState<T, WsError>

export function useResource<T>(path: string | null): Resource<T> {
  const [state, setState] = useState<State<T>>(() => rs.initial(path))
  const seq = useRef(0)
  const livePath = useRef(path)
  const mounted = useRef(false)

  const update = useCallback((fn: (s: State<T>) => State<T>) => {
    if (mounted.current) setState(fn)
  }, [])

  const fetchFor = useCallback(async (p: string, enterPath: boolean) => {
    const t: rs.Ticket = { path: p, seq: ++seq.current }
    update((s) => rs.begin(enterPath ? rs.enter(s, p) : s, t))
    try {
      const next = await ws.get<T>(p)
      update((s) => rs.resolve(s, t, next))
    } catch (e) {
      const err = e instanceof WsError ? e : new WsError(String(e), 0, null)
      update((s) => rs.reject(s, t, err))
    }
  }, [update])

  const reload = useCallback(async () => {
    if (path == null || livePath.current !== path) return
    await fetchFor(path, false)
  }, [path, fetchFor])

  const replace = useCallback((next: T) => {
    if (livePath.current !== path) return
    update((s) => rs.replace(s, path, next))
  }, [path, update])

  useEffect(() => {
    mounted.current = true
    livePath.current = path
    if (path == null) update((s) => rs.enter(s, null))
    else void fetchFor(path, true)
    return () => {
      mounted.current = false
    }
  }, [path, fetchFor, update])

  return { ...rs.view(state, path), reload, replace }
}
