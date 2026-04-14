export interface TailorSuccess {
  ok: true
  docx_path: string
  pdf_path: string
  run_id?: string
  message?: string
  warnings?: string[]
}

export type OllamaHealthState = {
  ready: boolean
  host: string
  model: string
  detail?: string
}

function apiBase(): string {
  return (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')
}

function apiUrl(path: string): string {
  const base = apiBase()
  if (!base) return path
  return `${base}${path.startsWith('/') ? path : `/${path}`}`
}

function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v)
}

/** Parses ``/api/health`` — expects ``ollama`` block from the FastAPI backend. */
export function parseOllamaHealth(health: unknown): OllamaHealthState {
  const fallback: OllamaHealthState = {
    ready: false,
    host: 'http://127.0.0.1:11434',
    model: 'llama3.2',
    detail: 'Invalid health payload',
  }
  if (!isRecord(health)) return fallback

  const ollama = health.ollama
  if (!isRecord(ollama)) return { ...fallback, detail: 'Missing ollama section in health response' }

  const reachable = ollama.reachable === true
  const modelAvailable = ollama.model_available === true
  const host = typeof ollama.host === 'string' && ollama.host ? ollama.host : fallback.host
  const model = typeof ollama.model === 'string' && ollama.model ? ollama.model : fallback.model
  const detail = typeof ollama.detail === 'string' ? ollama.detail : undefined

  return {
    ready: reachable && modelAvailable,
    host,
    model,
    detail,
  }
}

export async function fetchHealth(): Promise<unknown> {
  const res = await fetch(apiUrl('/api/health'))
  if (!res.ok) {
    const text = await res.text().catch(() => '')
    throw new Error(text || `Health check failed (${res.status})`)
  }
  return res.json() as Promise<unknown>
}

export async function tailorResume(jobDescription: string): Promise<TailorSuccess> {
  const res = await fetch(apiUrl('/api/tailor'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ job_description: jobDescription }),
  })

  const raw: unknown = await res.json().catch(() => ({}))
  if (!res.ok) {
    const message = formatErrorBody(raw, res.status)
    throw new Error(message)
  }

  if (!isRecord(raw) || raw.ok !== true) {
    throw new Error('Unexpected response from server')
  }

  const docx = raw.docx_path
  const pdf = raw.pdf_path
  if (typeof docx !== 'string' || typeof pdf !== 'string') {
    throw new Error('Response missing docx_path or pdf_path')
  }

  return {
    ok: true,
    docx_path: docx,
    pdf_path: pdf,
    run_id: typeof raw.run_id === 'string' ? raw.run_id : undefined,
    message: typeof raw.message === 'string' ? raw.message : undefined,
    warnings: Array.isArray(raw.warnings)
      ? raw.warnings.filter((w): w is string => typeof w === 'string')
      : undefined,
  }
}

function formatErrorBody(raw: unknown, status: number): string {
  if (typeof raw === 'string' && raw.trim()) return raw
  if (!isRecord(raw)) return `Request failed (${status})`

  if (typeof raw.detail === 'string') return raw.detail
  if (isRecord(raw.detail)) {
    const d = raw.detail
    if (typeof d.error === 'string') return d.error
    if (typeof d.msg === 'string') return d.msg
  }
  if (Array.isArray(raw.detail)) {
    const parts = raw.detail
      .map((d) => {
        if (typeof d === 'string') return d
        if (isRecord(d) && typeof d.msg === 'string') return d.msg
        return ''
      })
      .filter(Boolean)
    if (parts.length) return parts.join('; ')
  }
  if (typeof raw.message === 'string') return raw.message
  return `Request failed (${status})`
}
