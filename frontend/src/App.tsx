import { type FormEvent, useCallback, useEffect, useMemo, useState } from 'react'
import { fetchHealth, parseOllamaHealth, tailorResume, type OllamaHealthState, type TailorSuccess } from './api'

type CopyKey = 'docx' | 'pdf'

export default function App() {
  const [jobDescription, setJobDescription] = useState('')
  const [ollama, setOllama] = useState<OllamaHealthState | null>(null)
  const [healthError, setHealthError] = useState<string | null>(null)
  const [loadingHealth, setLoadingHealth] = useState(true)
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [result, setResult] = useState<TailorSuccess | null>(null)
  const [copied, setCopied] = useState<CopyKey | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoadingHealth(true)
    setHealthError(null)
    fetchHealth()
      .then((data) => {
        if (cancelled) return
        setOllama(parseOllamaHealth(data))
      })
      .catch((e: unknown) => {
        if (cancelled) return
        setOllama(null)
        setHealthError(e instanceof Error ? e.message : 'Health check failed')
      })
      .finally(() => {
        if (!cancelled) setLoadingHealth(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  const canSubmit = useMemo(() => {
    return (
      Boolean(ollama?.ready) &&
      jobDescription.trim().length > 0 &&
      !submitting &&
      !loadingHealth
    )
  }, [ollama, jobDescription, submitting, loadingHealth])

  const handleSubmit = useCallback(
    async (e: FormEvent) => {
      e.preventDefault()
      if (!canSubmit) return
      setSubmitError(null)
      setResult(null)
      setSubmitting(true)
      try {
        const data = await tailorResume(jobDescription)
        setResult(data)
      } catch (err: unknown) {
        setSubmitError(err instanceof Error ? err.message : 'Request failed')
      } finally {
        setSubmitting(false)
      }
    },
    [jobDescription, canSubmit],
  )

  const copyPath = useCallback(async (key: CopyKey, path: string) => {
    try {
      await navigator.clipboard.writeText(path)
      setCopied(key)
      window.setTimeout(() => setCopied((c) => (c === key ? null : c)), 2000)
    } catch {
      setSubmitError('Could not copy to clipboard')
    }
  }, [])

  return (
    <div>
      <h1>Tailor resume to job</h1>
      <p className="subtitle">
        Paste a job description and run the pipeline. The backend calls <strong>Ollama</strong> locally (
        <code>llama3.2</code> by default). Output files are saved on the machine running the API; paths are
        returned here for copy and Explorer.
      </p>

      <form className="stack" onSubmit={handleSubmit}>
        {healthError ? (
          <div className="banner error" role="alert">
            Could not load <code>/api/health</code>: {healthError}. Start the FastAPI server (for example on
            port 8000) or set <code>VITE_API_BASE_URL</code> in <code>.env.development</code>.
          </div>
        ) : null}

        {!healthError && !loadingHealth && ollama && !ollama.ready ? (
          <div className="banner warn" role="status">
            <p>
              Ollama is not ready. Host: <code>{ollama.host}</code>, model: <code>{ollama.model}</code>.
            </p>
            {ollama.detail ? <p>{ollama.detail}</p> : null}
            <p className="hint">
              Install Ollama, run <code>ollama serve</code>, then <code>ollama pull {ollama.model}</code>.
            </p>
          </div>
        ) : null}

        {!healthError && !loadingHealth && ollama?.ready ? (
          <p className="hint" role="status">
            Using Ollama at <code>{ollama.host}</code> — model <code>{ollama.model}</code>.
          </p>
        ) : null}

        <div>
          <label htmlFor="jd">Job description</label>
          <textarea
            id="jd"
            name="job_description"
            value={jobDescription}
            onChange={(ev) => setJobDescription(ev.target.value)}
            placeholder="Paste the full job description…"
            required
            disabled={submitting}
          />
        </div>

        <button type="submit" className="primary" disabled={!canSubmit}>
          {submitting ? 'Running…' : 'Tailor resume'}
        </button>

        {submitError ? (
          <div className="banner error" role="alert">
            {submitError}
          </div>
        ) : null}
      </form>

      {result ? (
        <div className="success" style={{ marginTop: '1.75rem' }} role="status">
          <h2>Saved on server</h2>
          {result.message ? <p className="meta">{result.message}</p> : null}
          <div className="path-row">
            <span className="path-label">DOCX</span>
            <code className="path-value">{result.docx_path}</code>
            <button
              type="button"
              className="ghost"
              onClick={() => copyPath('docx', result.docx_path)}
              disabled={submitting}
            >
              {copied === 'docx' ? 'Copied' : 'Copy path'}
            </button>
          </div>
          <div className="path-row">
            <span className="path-label">PDF</span>
            <code className="path-value">{result.pdf_path}</code>
            <button
              type="button"
              className="ghost"
              onClick={() => copyPath('pdf', result.pdf_path)}
              disabled={submitting}
            >
              {copied === 'pdf' ? 'Copied' : 'Copy path'}
            </button>
          </div>
          {result.run_id ? (
            <p className="meta">
              Run ID: <code>{result.run_id}</code>
            </p>
          ) : null}
          {result.warnings && result.warnings.length > 0 ? (
            <ul className="warnings">
              {result.warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          ) : null}
          <p className="meta">
            Tip (Windows): press Win+R, run <code>{'explorer /select,"…"'}</code> and paste the DOCX path
            between the quotes.
          </p>
        </div>
      ) : null}
    </div>
  )
}
