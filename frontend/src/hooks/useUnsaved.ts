import { useEffect, useId } from "react"

export const UNSAVED_PROMPT = "You have unsaved changes in this workspace. Leave and discard them?"

const dirty = new Set<string>()

export function hasUnsavedWork(): boolean {
  return dirty.size > 0
}

function onBeforeUnload(e: BeforeUnloadEvent) {
  if (dirty.size === 0) return
  e.preventDefault()
  e.returnValue = UNSAVED_PROMPT
}

export function useUnsaved(isDirty: boolean) {
  const key = useId()
  useEffect(() => {
    if (isDirty) dirty.add(key)
    else dirty.delete(key)
    if (dirty.size > 0) window.addEventListener("beforeunload", onBeforeUnload)
    else window.removeEventListener("beforeunload", onBeforeUnload)
    return () => {
      dirty.delete(key)
      if (dirty.size === 0) window.removeEventListener("beforeunload", onBeforeUnload)
    }
  }, [isDirty, key])
  // Clear synchronously before a successful save triggers hash navigation. React may batch
  // the saved-state render until after the hashchange handler has checked this set.
  return () => {
    dirty.delete(key)
    if (dirty.size === 0) window.removeEventListener("beforeunload", onBeforeUnload)
  }
}
