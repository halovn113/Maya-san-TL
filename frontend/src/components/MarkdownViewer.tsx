/**
 * MarkdownViewer — renders markdown memory files with syntax highlighting.
 * Used in Memory view for glossary, characters, summaries, etc.
 */

import ReactMarkdown from 'react-markdown'

interface MarkdownViewerProps {
  content: string
}

export default function MarkdownViewer({ content }: MarkdownViewerProps) {
  if (!content || content.trim() === '') {
    return (
      <div className="text-sm text-muted italic">
        No content yet. Run Director AI analysis to generate.
      </div>
    )
  }

  return (
    <div className="prose prose-invert prose-sm max-w-none">
      <ReactMarkdown
        components={{
          h1: ({ children }) => (
            <h1 className="text-xl font-bold text-ink mb-3 mt-0">{children}</h1>
          ),
          h2: ({ children }) => (
            <h2 className="text-base font-semibold text-ink mb-2 mt-4 border-b border-line pb-1">
              {children}
            </h2>
          ),
          h3: ({ children }) => (
            <h3 className="text-sm font-medium text-ink/80 mb-1 mt-3">{children}</h3>
          ),
          p: ({ children }) => (
            <p className="text-sm text-muted leading-relaxed mb-2">{children}</p>
          ),
          ul: ({ children }) => (
            <ul className="text-sm text-muted list-disc list-inside space-y-0.5 mb-2">{children}</ul>
          ),
          li: ({ children }) => (
            <li className="text-muted">{children}</li>
          ),
          strong: ({ children }) => (
            <strong className="text-ink font-semibold">{children}</strong>
          ),
          em: ({ children }) => (
            <em className="text-muted italic">{children}</em>
          ),
          code: ({ children }) => (
            <code className="bg-surface-alt text-ink/80 px-1 py-0.5 rounded text-xs">{children}</code>
          ),
          pre: ({ children }) => (
            <pre className="bg-surface border border-line rounded-lg p-3 text-xs text-ink/80 overflow-x-auto mb-2">
              {children}
            </pre>
          ),
          hr: () => <hr className="border-line my-3" />,
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  )
}
