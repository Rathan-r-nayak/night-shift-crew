import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import rehypeRaw from 'rehype-raw'
import { FileText } from 'lucide-react'

export default function ReportTab({ markdown }) {
  return (
    <div className="panel-card report-card">
      <div className="panel-header">
        <div className="panel-title-row">
          <FileText size={16} className="icon-sky" />
          <h3>Morning Report</h3>
        </div>
      </div>
      {markdown ? (
        <article className="markdown-body">
          <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeRaw]}>
            {markdown}
          </ReactMarkdown>
        </article>
      ) : (
        <div className="empty-state">
          No morning report has been generated for this run yet.
        </div>
      )}
    </div>
  )
}
