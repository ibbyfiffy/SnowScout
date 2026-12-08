import assert from 'node:assert/strict'
import test from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'

import { InvestigationMarkdown } from './investigationMarkdown.ts'

function render(markdown: string): string {
  return renderToStaticMarkup(createElement(InvestigationMarkdown, { markdown }))
}

test('InvestigationMarkdown renders headings, emphasis, lists, tables, and links', () => {
  const html = render([
    '## Key Findings',
    '- **Mount Washington** leads the comparison.',
    '- Use `Analyze the slope at Mount Washington, NH.` to request terrain analysis.',
    '',
    '## Weather',
    '| Rank | Destination | Weather |',
    '| --- | --- | --- |',
    '| 1 | Mount Washington | 4.25 in snowfall |',
    '',
    'See [Official bulletin](https://example.test/bulletin) for more.',
  ].join('\n'))

  assert.match(html, /<h2>Key Findings<\/h2>/)
  assert.match(html, /<strong>Mount Washington<\/strong>/)
  assert.match(html, /<code>Analyze the slope at Mount Washington, NH\.<\/code>/)
  assert.match(html, /<ul>/)
  assert.match(html, /<table>/)
  assert.match(html, /href="https:\/\/example.test\/bulletin"/)
})

test('InvestigationMarkdown escapes raw HTML and blocks unsafe link protocols', () => {
  const html = render('<script>alert(1)</script> [bad](javascript:alert(1)) https://example.test/path')
  assert.match(html, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/)
  assert.doesNotMatch(html, /href="javascript:/)
  assert.match(html, /href="https:\/\/example.test\/path"/)
})
