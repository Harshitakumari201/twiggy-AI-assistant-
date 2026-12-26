import { History, MessageSquarePlus, MessageSquareText, PanelLeftClose, Trash2 } from 'lucide-react'
import type { ChatThreadSummary } from '../types/twiggy'

interface ChatHistorySidebarProps {
  open: boolean
  threads: ChatThreadSummary[]
  activeThreadId: string | null
  onSelectThread: (threadId: string) => void
  onDeleteThread: (threadId: string) => void
  onNewChat: () => void
  onClose: () => void
}

function formatRelativeTime(iso?: string | null): string | null {
  if (!iso) return null
  const ts = new Date(iso).getTime()
  if (Number.isNaN(ts)) return null
  const diffSec = Math.max(0, Math.floor((Date.now() - ts) / 1000))
  if (diffSec < 60) return 'Just now'
  const diffMin = Math.floor(diffSec / 60)
  if (diffMin < 60) return `${diffMin}m ago`
  const diffHr = Math.floor(diffMin / 60)
  if (diffHr < 24) return `${diffHr}h ago`
  const diffDay = Math.floor(diffHr / 24)
  if (diffDay === 1) return 'Yesterday'
  if (diffDay < 7) return `${diffDay}d ago`
  return new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

export function ChatHistorySidebar({
  open,
  threads,
  activeThreadId,
  onSelectThread,
  onDeleteThread,
  onNewChat,
  onClose,
}: ChatHistorySidebarProps) {
  if (!open) return null

  return (
    <>
      {/* Mobile backdrop overlay (hidden on desktop md+) */}
      <div
        className="fixed inset-0 z-30 bg-slate-950/40 backdrop-blur-[1px] md:hidden"
        onClick={onClose}
        aria-hidden="true"
      />
      <aside className="fixed inset-y-0 left-0 z-40 flex w-72 max-w-[82vw] shrink-0 flex-col border-r border-slate-200 bg-slate-50 shadow-2xl md:static md:z-auto md:w-64 md:bg-slate-50/90 md:shadow-none">
      <div className="flex items-center justify-between border-b border-slate-200 px-3 py-2.5">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-700">
          <History className="h-3.5 w-3.5 text-brand-600" />
          Chat History
        </div>
        <button
          type="button"
          aria-label="Collapse chat history"
          onClick={onClose}
          className="rounded-md p-1 text-slate-400 transition hover:bg-slate-200/70 hover:text-slate-600"
        >
          <PanelLeftClose className="h-3.5 w-3.5" />
        </button>
      </div>

      <div className="p-2.5">
          <button
            type="button"
            onClick={() => {
              onNewChat()
              if (window.innerWidth < 768) onClose()
            }}
            className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 shadow-sm transition hover:border-brand-400 hover:bg-brand-50 hover:text-brand-700"
          >
          <MessageSquarePlus className="h-3.5 w-3.5" />
          New chat
        </button>
      </div>

      <div className="thin-scroll flex-1 space-y-1 overflow-y-auto px-2 pb-3">
        {threads.length === 0 ? (
          <div className="px-2 py-6 text-center text-[11px] text-slate-400">
            No previous chats yet.
            <br />
            Send a message to start saving history.
          </div>
        ) : (
          threads.map((thread) => {
            const active = thread.thread_id === activeThreadId
            const relTime = formatRelativeTime(thread.updated_at)
            return (
              <div
                key={thread.thread_id}
                className={`group flex items-start gap-1 rounded-lg border px-2 py-2 transition ${
                  active
                    ? 'border-brand-200 bg-brand-50 text-brand-900'
                    : 'border-transparent text-slate-700 hover:border-slate-200 hover:bg-white'
                }`}
              >
                <button
                  type="button"
                  onClick={() => {
                    onSelectThread(thread.thread_id)
                    if (window.innerWidth < 768) onClose()
                  }}
                  className="flex min-w-0 flex-1 items-start gap-2 text-left"
                >
                  <MessageSquareText
                    className={`mt-0.5 h-3.5 w-3.5 shrink-0 ${
                      active ? 'text-brand-600' : 'text-slate-400'
                    }`}
                  />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-xs font-medium leading-snug">{thread.title}</p>
                    <p className="mt-0.5 flex items-center gap-1 text-[10px] text-slate-400">
                      <span>{relTime ?? `${thread.message_count} msgs`}</span>
                      {relTime && (
                        <>
                          <span>·</span>
                          <span>{thread.message_count} msg{thread.message_count > 1 ? 's' : ''}</span>
                        </>
                      )}
                    </p>
                  </div>
                </button>
                <button
                  type="button"
                  aria-label="Delete chat"
                  title="Delete chat"
                  onClick={(e) => {
                    e.stopPropagation()
                    onDeleteThread(thread.thread_id)
                  }}
                  className="mt-0.5 shrink-0 rounded p-1 text-slate-400 opacity-0 transition hover:bg-red-50 hover:text-red-600 focus:opacity-100 group-hover:opacity-100"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            )
          })
        )}
      </div>
    </aside>
    </>
  )
}
