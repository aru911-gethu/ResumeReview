export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

async function parse(res: Response): Promise<unknown> {
  const text = await res.text()
  if (!res.ok) {
    let detail = `${res.status}`
    try {
      const body = JSON.parse(text)
      if (typeof body.detail === "string") detail = body.detail
    } catch {
      /* keep status */
    }
    throw new ApiError(detail, res.status)
  }
  return text ? JSON.parse(text) : null
}

export async function apiGet<T>(path: string): Promise<T> {
  return parse(await fetch(path)) as Promise<T>
}

export async function apiPost<T>(path: string, body?: unknown): Promise<T> {
  return parse(
    await fetch(path, {
      method: "POST",
      mode: "same-origin",
      headers: body
        ? { "Content-Type": "application/json", "X-Forge-Request": "same-origin" }
        : { "X-Forge-Request": "same-origin" },
      body: body ? JSON.stringify(body) : undefined,
    }),
  ) as Promise<T>
}

// Finalize returns a file, not JSON.
export async function downloadFinalize(jobId: number): Promise<void> {
  const res = await fetch(`/api/jobs/${jobId}/finalize`, {
    method: "POST",
    mode: "same-origin",
    headers: { "X-Forge-Request": "same-origin" },
  })
  if (!res.ok) throw new ApiError(`finalize ${res.status}`, res.status)
  const blob = await res.blob()
  const url = URL.createObjectURL(blob)
  const a = document.createElement("a")
  a.href = url
  a.download = `resume-${jobId}.docx`
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}
