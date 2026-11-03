import type { ReactNode } from 'react'

type AccordionSectionProps = {
  children: ReactNode
  defaultOpen?: boolean
  subtitle?: string
  title: string
  tone?: 'default' | 'muted'
}

export function AccordionSection({
  children,
  defaultOpen = false,
  subtitle,
  title,
  tone = 'default',
}: AccordionSectionProps) {
  return (
    <details
      className={`accordion-section ${tone === 'muted' ? 'accordion-section--muted' : ''}`}
      open={defaultOpen}
    >
      <summary className="accordion-summary">
        <div className="accordion-summary-text">
          <h2>{title}</h2>
          {subtitle ? <p>{subtitle}</p> : null}
        </div>
        <span className="accordion-indicator" aria-hidden="true"></span>
      </summary>

      <div className="accordion-content">{children}</div>
    </details>
  )
}
