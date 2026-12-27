import { Fragment, ReactNode } from 'react'

interface MessageContentProps {
  content: string
}

const LONG_ID_RE = /\b((?:ord|conf)_[a-f0-9]{8})[a-f0-9]{8,}\b/gi

/** Shorten long UUID-based order/confirmation tokens visually while keeping full value on hover. */
function renderTextWithShortIds(text: string, keyPrefix: string): ReactNode[] {
  const parts: ReactNode[] = []
  let lastIndex = 0
  let match: RegExpExecArray | null
  LONG_ID_RE.lastIndex = 0

  while ((match = LONG_ID_RE.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parts.push(<Fragment key={`${keyPrefix}_t_${lastIndex}`}>{text.slice(lastIndex, match.index)}</Fragment>)
    }
    const fullId = match[0]
    const shortId = `${match[1]}…`
    parts.push(
      <span
        key={`${keyPrefix}_id_${match.index}`}
        title={fullId}
        className="whitespace-nowrap font-mono text-[12px]"
      >
        {shortId}
      </span>,
    )
    lastIndex = match.index + fullId.length
  }

  if (lastIndex < text.length) {
    parts.push(<Fragment key={`${keyPrefix}_end`}>{text.slice(lastIndex)}</Fragment>)
  }
  return parts
}

/** Lightweight safe Markdown renderer for bold, inline code, and bullet/numbered lists. */
export function MessageContent({ content }: MessageContentProps) {
  const lines = content.split('\n')
  const blocks: ReactNode[] = []
  let listItems: string[] = []
  let listType: 'ul' | 'ol' | null = null

  const flushList = (key: string) => {
    if (!listItems.length || !listType) return
    const items = listItems.map((item, idx) => (
      <li key={idx} className="break-words leading-relaxed">
        {renderInline(item, `${key}_${idx}`)}
      </li>
    ))
    blocks.push(
      listType === 'ul' ? (
        <ul key={key} className="my-1.5 ml-4 list-disc space-y-1 marker:text-brand-500">
          {items}
        </ul>
      ) : (
        <ol key={key} className="my-1.5 ml-4 list-decimal space-y-1 marker:font-semibold marker:text-slate-500">
          {items}
        </ol>
      ),
    )
    listItems = []
    listType = null
  }

  lines.forEach((rawLine, idx) => {
    const line = rawLine.trimEnd()
    const bulletMatch = line.match(/^\s*[-*]\s+(.*)$/)
    const numberedMatch = line.match(/^\s*\d+\.\s+(.*)$/)

    if (bulletMatch) {
      if (listType && listType !== 'ul') flushList(`list_${idx}`)
      listType = 'ul'
      listItems.push(bulletMatch[1])
      return
    }
    if (numberedMatch) {
      if (listType && listType !== 'ol') flushList(`list_${idx}`)
      listType = 'ol'
      listItems.push(numberedMatch[1])
      return
    }

    flushList(`list_${idx}`)
    if (!line.trim()) {
      return
    }
    if (line.startsWith('### ')) {
      blocks.push(
        <h3 key={`h_${idx}`} className="mt-2 break-words text-sm font-bold text-slate-900">
          {renderInline(line.slice(4), `h_${idx}`)}
        </h3>,
      )
      return
    }
    if (line.startsWith('## ')) {
      blocks.push(
        <h2 key={`h_${idx}`} className="mt-2 break-words text-sm font-bold text-slate-900">
          {renderInline(line.slice(3), `h_${idx}`)}
        </h2>,
      )
      return
    }
    blocks.push(
      <p key={`p_${idx}`} className="my-1 break-words leading-relaxed">
        {renderInline(line, `p_${idx}`)}
      </p>,
    )
  })

  flushList('list_end')

  return <div className="min-w-0 space-y-0.5 break-words text-sm">{blocks}</div>
}

function renderInline(text: string, keyPrefix: string): ReactNode[] {
  const tokens = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g)
  return tokens.map((tok, i) => {
    if (tok.startsWith('**') && tok.endsWith('**') && tok.length > 4) {
      return (
        <strong key={`${keyPrefix}_b_${i}`} className="font-semibold text-slate-900">
          {renderTextWithShortIds(tok.slice(2, -2), `${keyPrefix}_b_${i}`)}
        </strong>
      )
    }
    if (tok.startsWith('`') && tok.endsWith('`') && tok.length > 2) {
      const inner = tok.slice(1, -1)
      const isLongId = /^(?:ord|conf)_[a-f0-9]{16,}$/i.test(inner.trim())
      const display = isLongId ? `${inner.trim().slice(0, 12)}…` : inner
      return (
        <code
          key={`${keyPrefix}_c_${i}`}
          title={isLongId ? inner : undefined}
          className="inline-block max-w-full break-all rounded bg-slate-200/70 px-1.5 py-0.5 font-mono text-[12px] text-slate-800"
        >
          {display}
        </code>
      )
    }
    return <Fragment key={`${keyPrefix}_f_${i}`}>{renderTextWithShortIds(tok, `${keyPrefix}_f_${i}`)}</Fragment>
  })
}
