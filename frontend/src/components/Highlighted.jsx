// Texto plano con los hallazgos del control previo resaltados (<mark>).
export default function Highlighted({ text, findings = [], className = '' }) {
  const parts = []
  let pos = 0
  for (const [i, f] of [...findings].sort((a, b) => a.start - b.start).entries()) {
    if (f.start < pos) continue
    parts.push(text.slice(pos, f.start))
    parts.push(
      <mark key={i} className="finding" data-kind={f.kind}>
        {text.slice(f.start, f.end)}
      </mark>,
    )
    pos = f.end
  }
  parts.push(text.slice(pos))
  return <div className={`whitespace-pre-wrap break-words ${className}`}>{parts}</div>
}
