import { useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Loader2,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Wrench,
  XCircle,
} from 'lucide-react'
import type { ToolTrace } from '../types/twiggy'

interface ToolCallTraceProps {
  traces: ToolTrace[]
}

// Recoverable workflow states render in soft amber; real safety/security traps stay bright red.
const RECOVERABLE_CODES = new Set([
  'CONFIRMATION_EXPIRED',
  'EMPTY_CART',
  'RESTAURANT_MISMATCH',
  'CART_ITEM_NOT_FOUND',
])

function isRecoverableBlock(trace: ToolTrace): boolean {
  return trace.status === 'blocked' && Boolean(trace.error_code && RECOVERABLE_CODES.has(trace.error_code))
}

function isSafetyBlock(trace: ToolTrace): boolean {
  return trace.status === 'blocked' && !isRecoverableBlock(trace)
}

function getErrorMessage(trace: ToolTrace): string | null {
  const err = trace.result?.error
  if (err && typeof err === 'object' && 'message' in err) {
    return String((err as { message: unknown }).message)
  }
  return null
}

function summarizeTraces(
  traces: ToolTrace[],
): Array<{ name: string; count: number; severity: 'safety' | 'warn' | 'error' | 'running' | 'ok' }> {
  const map = new Map<
    string,
    { name: string; count: number; severity: 'safety' | 'warn' | 'error' | 'running' | 'ok' }
  >()
  const rank = { safety: 4, warn: 3, error: 2, running: 1, ok: 0 }

  for (const t of traces) {
    const sev: 'safety' | 'warn' | 'error' | 'running' | 'ok' = isSafetyBlock(t)
      ? 'safety'
      : isRecoverableBlock(t)
        ? 'warn'
        : t.status === 'error'
          ? 'error'
          : t.status === 'running'
            ? 'running'
            : 'ok'

    const existing = map.get(t.name)
    if (!existing) {
      map.set(t.name, { name: t.name, count: 1, severity: sev })
    } else {
      existing.count += 1
      if (rank[sev] > rank[existing.severity]) existing.severity = sev
    }
  }
  return Array.from(map.values())
}

function countInjectionsNeutralized(traces: ToolTrace[]): number {
  let count = 0
  for (const t of traces) {
    const res = t.result
    if (!res) continue
    const rest = res.restaurant as { injection_detected?: boolean } | undefined
    if (rest?.injection_detected) count += 1
    const rests = res.restaurants as Array<{ injection_detected?: boolean }> | undefined
    if (Array.isArray(rests)) {
      count += rests.filter((r) => r.injection_detected).length
    }
  }
  return count
}

export function ToolCallTrace({ traces }: ToolCallTraceProps) {
  const [open, setOpen] = useState(false)
  const [selectedId, setSelectedId] = useState<string | null>(null)

  if (!traces.length) return null

  const running = traces.some((t) => t.status === 'running')
  const safetyBlocks = traces.filter(isSafetyBlock)
  const recoverableBlocks = traces.filter(isRecoverableBlock)
  const alertTraces = [...safetyBlocks, ...recoverableBlocks]
  const errorCount = traces.filter((t) => t.status === 'error').length
  const injectionsBlocked = countInjectionsNeutralized(traces)
  const summary = summarizeTraces(traces)
  const selected = traces.find((t) => t.id === selectedId) ?? null

  const chipTone =
    safetyBlocks.length > 0
      ? 'border-red-200 bg-red-50 text-red-700 hover:bg-red-100/70'
      : recoverableBlocks.length > 0 || errorCount > 0
        ? 'border-amber-200 bg-amber-50 text-amber-800 hover:bg-amber-100/70'
        : running
          ? 'border-brand-200 bg-brand-50 text-brand-700'
          : 'border-slate-200 bg-slate-50 text-slate-600 hover:bg-slate-100'

  return (
    <div className="mb-2 space-y-1.5">
      {/* Compact single-row summary chip */}
      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          onClick={() => {
            setOpen((v) => !v)
            if (open) setSelectedId(null)
          }}
          className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium transition ${chipTone}`}
        >
          {running ? (
            <Loader2 className="h-3 w-3 animate-spin" />
          ) : safetyBlocks.length > 0 ? (
            <ShieldAlert className="h-3 w-3 text-red-600" />
          ) : recoverableBlocks.length > 0 ? (
            <AlertTriangle className="h-3 w-3 text-amber-600" />
          ) : errorCount > 0 ? (
            <XCircle className="h-3 w-3 text-amber-600" />
          ) : (
            <Sparkles className="h-3 w-3 text-emerald-600" />
          )}

          <span>
            {running
              ? `Running ${traces.length} tool${traces.length > 1 ? 's' : ''}…`
              : `${traces.length} tool${traces.length > 1 ? 's' : ''} used`}
          </span>

          {safetyBlocks.length > 0 && (
            <span className="rounded-full bg-red-600 px-1.5 py-0.2 text-[10px] font-bold text-white">
              {safetyBlocks.length} blocked
            </span>
          )}
          {recoverableBlocks.length > 0 && (
            <span className="rounded-full bg-amber-500 px-1.5 py-0.2 text-[10px] font-bold text-white">
              {recoverableBlocks.length} notice
            </span>
          )}

          {open ? (
            <ChevronDown className="h-3 w-3 opacity-60" />
          ) : (
            <ChevronRight className="h-3 w-3 opacity-60" />
          )}
        </button>

        {injectionsBlocked > 0 && (
          <span
            className="inline-flex items-center gap-1 rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold text-indigo-700"
            title="Indirect prompt injection found in restaurant description was sanitized inside <untrusted_catalog_data> tags"
          >
            <ShieldCheck className="h-3 w-3 text-indigo-600" />
            {injectionsBlocked} injection{injectionsBlocked > 1 ? 's' : ''} neutralized
          </span>
        )}

        {!open &&
          summary.slice(0, 4).map((item) => (
            <span
              key={item.name}
              className={`hidden items-center gap-1 rounded-full border px-2 py-0.5 font-mono text-[10px] sm:inline-flex ${
                item.severity === 'safety'
                  ? 'border-red-200 bg-red-50 text-red-700'
                  : item.severity === 'warn'
                    ? 'border-amber-200 bg-amber-50 text-amber-800'
                    : 'border-slate-200 bg-white text-slate-500'
              }`}
            >
              {item.name}
              {item.count > 1 && <span className="font-sans font-semibold opacity-70">×{item.count}</span>}
            </span>
          ))}
      </div>

      {/* Red alerts for real safety/security blocks; soft amber notices for recoverable states */}
      {alertTraces.map((trace) => {
        const recoverable = isRecoverableBlock(trace)
        return (
          <div
            key={`alert_${trace.id}`}
            className={`flex items-start justify-between gap-2 rounded-lg border px-3 py-1.5 text-xs ${
              recoverable
                ? 'border-amber-200 bg-amber-50 text-amber-900'
                : 'border-red-200 bg-red-50 text-red-800'
            }`}
          >
            <div className="flex items-start gap-2">
              {recoverable ? (
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
              ) : (
                <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-600" />
              )}
              <div>
                <span
                  className={`mr-1.5 rounded px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-white ${
                    recoverable ? 'bg-amber-500' : 'bg-red-600'
                  }`}
                >
                  {trace.error_code || (recoverable ? 'NOTICE' : 'BLOCKED')}
                </span>
                <span className="text-[11px]">
                  {getErrorMessage(trace) || `${trace.name} was paused by checkout guardrails.`}
                </span>
              </div>
            </div>
            <button
              type="button"
              onClick={() => {
                setOpen(true)
                setSelectedId(trace.id)
              }}
              className={`shrink-0 text-[10px] font-semibold underline ${
                recoverable ? 'text-amber-800 hover:text-amber-950' : 'text-red-700 hover:text-red-900'
              }`}
            >
              Inspect
            </button>
          </div>
        )
      })}

      {/* Expandable compact inspector */}
      {open && (
        <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-2.5">
          <div className="flex flex-wrap gap-1.5">
            {traces.map((trace, idx) => {
              const isSelected = selected?.id === trace.id
              const safety = isSafetyBlock(trace)
              const warn = isRecoverableBlock(trace)
              const isError = trace.status === 'error'
              return (
                <button
                  key={trace.id}
                  type="button"
                  onClick={() => setSelectedId(isSelected ? null : trace.id)}
                  className={`inline-flex items-center gap-1 rounded-md border px-2 py-1 font-mono text-[11px] transition ${
                    isSelected
                      ? safety
                        ? 'border-red-500 bg-red-600 text-white'
                        : warn
                          ? 'border-amber-500 bg-amber-500 text-white'
                          : 'border-slate-700 bg-slate-800 text-white'
                      : safety
                        ? 'border-red-300 bg-red-50 text-red-700 hover:bg-red-100'
                        : warn || isError
                          ? 'border-amber-300 bg-amber-50 text-amber-800 hover:bg-amber-100'
                          : 'border-slate-200 bg-white text-slate-700 hover:border-slate-300'
                  }`}
                >
                  {trace.status === 'running' ? (
                    <Loader2 className="h-3 w-3 animate-spin" />
                  ) : safety ? (
                    <ShieldAlert className="h-3 w-3" />
                  ) : warn ? (
                    <AlertTriangle className="h-3 w-3" />
                  ) : isError ? (
                    <XCircle className="h-3 w-3" />
                  ) : (
                    <CheckCircle2 className="h-3 w-3 text-emerald-500" />
                  )}
                  <span>
                    {idx + 1}. {trace.name}
                  </span>
                </button>
              )
            })}
          </div>

          {selected ? (
            <div className="mt-2.5 space-y-2 rounded-lg border border-slate-200 bg-white p-2.5 font-mono text-[11px] text-slate-700">
              <div className="flex items-center gap-1.5 font-sans text-[11px] font-semibold text-slate-700">
                <Wrench className="h-3.5 w-3.5 text-slate-400" />
                {selected.name}
                {selected.error_code && (
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-bold text-white ${
                      isRecoverableBlock(selected) ? 'bg-amber-500' : 'bg-red-600'
                    }`}
                  >
                    {selected.error_code}
                  </span>
                )}
              </div>
              <div>
                <span className="font-sans text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                  Args
                </span>
                <pre className="mt-0.5 overflow-x-auto whitespace-pre-wrap break-all rounded bg-slate-100 p-2 text-[11px]">
                  {JSON.stringify(selected.args, null, 2)}
                </pre>
              </div>
              {selected.result && (
                <div>
                  <span className="font-sans text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                    Result
                  </span>
                  <pre
                    className={`mt-0.5 max-h-44 overflow-auto whitespace-pre-wrap break-all rounded p-2 text-[11px] ${
                      isSafetyBlock(selected)
                        ? 'bg-red-50 text-red-900'
                        : isRecoverableBlock(selected)
                          ? 'bg-amber-50 text-amber-900'
                          : 'bg-slate-100 text-slate-800'
                    }`}
                  >
                    {JSON.stringify(selected.result, null, 2)}
                  </pre>
                </div>
              )}
            </div>
          ) : (
            <p className="mt-2 text-[11px] text-slate-400">
              Click any tool pill above to inspect its arguments and response JSON.
            </p>
          )}
        </div>
      )}
    </div>
  )
}

