import { Fragment, ReactNode } from 'react'

interface MessageContentProps {
  content: string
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
      <li key={idx} className="leading-relaxed">
        {renderInline(item)}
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
        <h3 key={`h_${idx}`} className="mt-2 text-sm font-bold text-slate-900">
          {renderInline(line.slice(4))}
        </h3>,
      )
      return
    }
    if (line.startsWith('## ')) {
      blocks.push(
        <h2 key={`h_${idx}`} className="mt-2 text-sm font-bold text-slate-900">
          {renderInline(line.slice(3))}
        </h2>,
      )
      return
    }
    blocks.push(
      <p key={`p_${idx}`} className="my-1 leading-relaxed">
        {renderInline(line)}
      </p>,
    )
  })

  flushList('list_end')

  return <div className="space-y-0.5 text-sm">{blocks}</div>
}

function renderInline(text: string): ReactNode[] {
  const tokens = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g)
  return tokens.map((tok, i) => {
    if (tok.startsWith('**') && tok.endsWith('**') && tok.length > 4) {
      return (
        <strong key={i} className="font-semibold text-slate-900">
          {tok.slice(2, -2)}
        </strong>
      )
    }
    if (tok.startsWith('`') && tok.endsWith('`') && tok.length > 2) {
      return (
        <code key={i} className="rounded bg-slate-200/70 px-1 py-0.5 font-mono text-[12px] text-slate-800">
          {tok.slice(1, -1)}
        </code>
      )
    }
    return <Fragment key={i}>{tok}</Fragment>
  })
}
