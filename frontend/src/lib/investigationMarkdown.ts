import { Fragment, createElement, type ReactNode } from 'react'

type InvestigationMarkdownProps = {
  markdown: string
}

function safeUrl(url: string): string | null {
  try {
    const parsed = new URL(url)
    return parsed.protocol === 'http:' || parsed.protocol === 'https:' ? parsed.toString() : null
  } catch {
    return null
  }
}

function parseInline(text: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = []
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^\s)]+\)|https?:\/\/[^\s<]+)/g
  let lastIndex = 0
  let tokenIndex = 0

  for (const match of text.matchAll(pattern)) {
    const matched = match[0]
    const index = match.index ?? 0
    if (index > lastIndex) nodes.push(text.slice(lastIndex, index))
    if (matched.startsWith('**') && matched.endsWith('**')) {
      nodes.push(createElement('strong', { key: `${keyPrefix}-strong-${tokenIndex}` }, matched.slice(2, -2)))
    } else if (matched.startsWith('`') && matched.endsWith('`')) {
      nodes.push(createElement('code', { key: `${keyPrefix}-code-${tokenIndex}` }, matched.slice(1, -1)))
    } else if (matched.startsWith('[')) {
      const linkMatch = matched.match(/^\[([^\]]+)\]\((.+)\)$/)
      const label = linkMatch?.[1] ?? matched
      const href = linkMatch?.[2] ?? ''
      const safeHref = safeUrl(href)
      nodes.push(
        safeHref
          ? createElement('a', {
            key: `${keyPrefix}-link-${tokenIndex}`,
            href: safeHref,
            target: '_blank',
            rel: 'noreferrer',
          }, label)
          : matched,
      )
    } else {
      const safeHref = safeUrl(matched)
      nodes.push(
        safeHref
          ? createElement('a', {
            key: `${keyPrefix}-bare-${tokenIndex}`,
            href: safeHref,
            target: '_blank',
            rel: 'noreferrer',
          }, matched)
          : matched,
      )
    }
    lastIndex = index + matched.length
    tokenIndex += 1
  }

  if (lastIndex < text.length) nodes.push(text.slice(lastIndex))
  return nodes.length ? nodes : [text]
}

function splitTableRow(line: string): string[] {
  let trimmed = line.trim()
  if (trimmed.startsWith('|')) trimmed = trimmed.slice(1)
  if (trimmed.endsWith('|')) trimmed = trimmed.slice(0, -1)
  return trimmed.split('|').map((cell) => cell.trim())
}

function isTableDivider(line: string): boolean {
  const trimmed = line.trim()
  if (!trimmed.includes('|')) return false
  const cells = splitTableRow(trimmed)
  return cells.length > 0 && cells.every((cell) => /^:?-{3,}:?$/.test(cell))
}

function isTableStart(lines: string[], index: number): boolean {
  if (index + 1 >= lines.length) return false
  return splitTableRow(lines[index]).length > 1 && isTableDivider(lines[index + 1])
}

function parseBlocks(markdown: string): ReactNode[] {
  const lines = markdown.replace(/\r\n?/g, '\n').split('\n')
  const blocks: ReactNode[] = []
  let index = 0
  let blockIndex = 0

  while (index < lines.length) {
    const line = lines[index].trimEnd()
    if (!line.trim()) {
      index += 1
      continue
    }

    const headingMatch = line.match(/^(#{1,6})\s+(.+)$/)
    if (headingMatch) {
      const level = Math.min(headingMatch[1].length, 6)
      const tag = `h${level}`
      blocks.push(createElement(tag, { key: `block-${blockIndex}` }, parseInline(headingMatch[2].trim(), `heading-${blockIndex}`)))
      blockIndex += 1
      index += 1
      continue
    }

    if (isTableStart(lines, index)) {
      const header = splitTableRow(lines[index])
      index += 2
      const rows: string[][] = []
      while (index < lines.length) {
        const row = lines[index].trim()
        if (!row || !row.includes('|')) break
        rows.push(splitTableRow(row))
        index += 1
      }
      blocks.push(createElement(
        'div',
        { className: 'investigation-markdown-table', key: `block-${blockIndex}` },
        createElement(
          'table',
          null,
          createElement(
            'thead',
            null,
            createElement(
              'tr',
              null,
              ...header.map((cell, cellIndex) => createElement('th', { key: `th-${cellIndex}` }, parseInline(cell, `th-${blockIndex}-${cellIndex}`))),
            ),
          ),
          createElement(
            'tbody',
            null,
            ...rows.map((row, rowIndex) => createElement(
              'tr',
              { key: `row-${rowIndex}` },
              ...header.map((_, cellIndex) => createElement('td', { key: `td-${rowIndex}-${cellIndex}` }, parseInline(row[cellIndex] ?? '', `td-${blockIndex}-${rowIndex}-${cellIndex}`))),
            )),
          ),
        ),
      ))
      blockIndex += 1
      continue
    }

    const unorderedMatch = line.match(/^[-*]\s+(.+)$/)
    const orderedMatch = line.match(/^\d+\.\s+(.+)$/)
    if (unorderedMatch || orderedMatch) {
      const ordered = Boolean(orderedMatch)
      const items: string[] = []
      while (index < lines.length) {
        const current = lines[index].trim()
        const match = ordered ? current.match(/^\d+\.\s+(.+)$/) : current.match(/^[-*]\s+(.+)$/)
        if (!match) break
        items.push(match[1])
        index += 1
      }
      const tag = ordered ? 'ol' : 'ul'
      blocks.push(createElement(
        tag,
        { key: `block-${blockIndex}` },
        ...items.map((item, itemIndex) => createElement('li', { key: `li-${itemIndex}` }, parseInline(item, `li-${blockIndex}-${itemIndex}`))),
      ))
      blockIndex += 1
      continue
    }

    const paragraphLines: string[] = []
    while (index < lines.length) {
      const current = lines[index].trim()
      if (!current) break
      if (/^(#{1,6})\s+/.test(current) || isTableStart(lines, index) || /^[-*]\s+/.test(current) || /^\d+\.\s+/.test(current)) break
      paragraphLines.push(current)
      index += 1
    }
    blocks.push(createElement('p', { key: `block-${blockIndex}` }, parseInline(paragraphLines.join(' '), `p-${blockIndex}`)))
    blockIndex += 1
  }

  return blocks
}

export function InvestigationMarkdown({ markdown }: InvestigationMarkdownProps) {
  return createElement('div', { className: 'investigation-markdown' }, ...parseBlocks(markdown))
}

export function renderInvestigationMarkdown(markdown: string): ReactNode {
  return createElement(Fragment, null, ...parseBlocks(markdown))
}
