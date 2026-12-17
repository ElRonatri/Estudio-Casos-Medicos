import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { backend } from '../api.js'

// Sin HTML crudo (react-markdown lo ignora por defecto) y sin imágenes: una imagen remota
// haría una petición de red desde la ventana. Los enlaces se abren en el navegador del
// sistema (la ventana de la aplicación nunca navega fuera de la interfaz).
const components = {
  a: ({ href, children }) => (
    <a
      href={href}
      onClick={(e) => {
        e.preventDefault()
        if (/^https?:\/\//i.test(href ?? '')) backend.openUrl(href)
      }}
      className="text-indigo-600 underline decoration-indigo-300 underline-offset-2 hover:text-indigo-800 dark:text-indigo-300"
      title={href}
    >
      {children}
    </a>
  ),
  img: ({ alt }) => <span className="italic text-slate-500">[{alt || 'imagen'}]</span>,
}

export default function Markdown({ children, className = '' }) {
  return (
    <div className={`md ${className}`}>
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {children ?? ''}
      </ReactMarkdown>
    </div>
  )
}
