export interface Ticket {
  path: string
  seq: number
}

export interface ResourceState<T, E> {
  path: string | null
  data: T | undefined
  error: E | undefined
  loading: boolean
  active: Ticket | null
}

export interface ResourceView<T, E> {
  data: T | undefined
  error: E | undefined
  loading: boolean
}

export function initial<T, E>(path: string | null): ResourceState<T, E> {
  return { path, data: undefined, error: undefined, loading: path != null, active: null }
}

// Same path keeps last-good data and any in-flight fetch; a different path starts from nothing.
export function enter<T, E>(state: ResourceState<T, E>, path: string | null): ResourceState<T, E> {
  return state.path === path ? state : initial(path)
}

// State committed for an earlier path is never shown for the path being rendered, even before effects run.
export function view<T, E>(state: ResourceState<T, E>, path: string | null): ResourceView<T, E> {
  if (state.path !== path) return { data: undefined, error: undefined, loading: path != null }
  return { data: state.data, error: state.error, loading: state.loading }
}

const current = <T, E>(state: ResourceState<T, E>, t: Ticket) =>
  state.path === t.path && state.active?.seq === t.seq

export function begin<T, E>(state: ResourceState<T, E>, t: Ticket): ResourceState<T, E> {
  if (state.path !== t.path) return state
  return { ...state, loading: true, active: t }
}

export function resolve<T, E>(state: ResourceState<T, E>, t: Ticket, data: T): ResourceState<T, E> {
  if (!current(state, t)) return state
  return { ...state, data, error: undefined, loading: false, active: null }
}

export function reject<T, E>(state: ResourceState<T, E>, t: Ticket, error: E): ResourceState<T, E> {
  if (!current(state, t)) return state
  return { ...state, error, loading: false, active: null }
}

// A write response supersedes any read that was already in flight, so an older revision cannot overwrite it.
export function replace<T, E>(state: ResourceState<T, E>, path: string | null, data: T): ResourceState<T, E> {
  if (path == null || state.path !== path) return state
  return { ...state, data, loading: false, active: null }
}
