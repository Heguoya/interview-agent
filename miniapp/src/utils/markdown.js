// Self-contained Markdown -> structured node tree parser for uni-app.
// Output is rendered by MdContent/MdInline components (native <view>/<text>),
// so normal scoped CSS applies (unlike <rich-text> which ignores class styles).
// Supports: frontmatter strip, fenced code, ATX headings, hr, blockquote,
// GFM tables (with alignment), nested ordered/unordered lists, paragraphs,
// standalone image lines, and inline bold/italic/code/link/image/del.

function matchLink(str, i) {
  if (str[i] !== '[') return null
  const close = str.indexOf(']', i)
  if (close === -1) return null
  if (str[close + 1] !== '(') return null
  const parenEnd = str.indexOf(')', close + 1)
  if (parenEnd === -1) return null
  return { text: str.slice(i + 1, close), href: str.slice(close + 2, parenEnd), end: parenEnd + 1 }
}

function parseInline(str) {
  const nodes = []
  let buf = ''
  let i = 0
  const flush = () => { if (buf) { nodes.push({ type: 'text', text: buf }); buf = '' } }
  while (i < str.length) {
    const c = str[i]
    if (c === '`') {
      const end = str.indexOf('`', i + 1)
      if (end !== -1 && end > i + 1) {
        flush()
        nodes.push({ type: 'code', text: str.slice(i + 1, end) })
        i = end + 1
        continue
      }
    }
    if (c === '!' && str[i + 1] === '[') {
      const m = matchLink(str, i + 1)
      if (m) { flush(); nodes.push({ type: 'img', alt: m.text, src: m.href }); i = m.end; continue }
    }
    if (c === '[') {
      const m = matchLink(str, i)
      if (m) { flush(); nodes.push({ type: 'link', href: m.href, nodes: parseInline(m.text) }); i = m.end; continue }
    }
    if (c === '*' && str[i + 1] === '*') {
      const end = str.indexOf('**', i + 2)
      if (end !== -1) { flush(); nodes.push({ type: 'strong', nodes: parseInline(str.slice(i + 2, end)) }); i = end + 2; continue }
    }
    if (c === '_' && str[i + 1] === '_') {
      const end = str.indexOf('__', i + 2)
      if (end !== -1) { flush(); nodes.push({ type: 'strong', nodes: parseInline(str.slice(i + 2, end)) }); i = end + 2; continue }
    }
    if (c === '*') {
      const end = str.indexOf('*', i + 1)
      if (end !== -1 && end > i + 1) { flush(); nodes.push({ type: 'em', nodes: parseInline(str.slice(i + 1, end)) }); i = end + 1; continue }
    }
    if (c === '_') {
      const end = str.indexOf('_', i + 1)
      if (end !== -1 && end > i + 1) { flush(); nodes.push({ type: 'em', nodes: parseInline(str.slice(i + 1, end)) }); i = end + 1; continue }
    }
    if (c === '~' && str[i + 1] === '~') {
      const end = str.indexOf('~~', i + 2)
      if (end !== -1) { flush(); nodes.push({ type: 'del', nodes: parseInline(str.slice(i + 2, end)) }); i = end + 2; continue }
    }
    buf += c
    i++
  }
  flush()
  return nodes
}

function splitRow(line) {
  let s = line.trim().replace(/^\|/, '').replace(/\|$/, '')
  return s.split('|').map((c) => c.trim())
}

function listItemMeta(line) {
  const m = line.match(/^(\s*)([-*+]|\d+\.)\s+(.*)$/)
  if (!m) return null
  return { indent: m[1].replace(/\t/g, '    ').length, ordered: /\d+\./.test(m[2]), content: m[3] }
}

function indentOf(line) {
  return line.match(/^(\s*)/)[1].replace(/\t/g, '    ').length
}

function buildItems(region) {
  const items = []
  const stack = []
  for (const raw of region) {
    const meta = listItemMeta(raw)
    if (!meta) continue
    const item = { indent: meta.indent, ordered: meta.ordered, nodes: parseInline(meta.content), children: [] }
    while (stack.length && stack[stack.length - 1].indent >= item.indent) stack.pop()
    if (stack.length === 0) items.push(item)
    else stack[stack.length - 1].children.push(item)
    stack.push(item)
  }
  return items
}

function itemsToListBlock(items) {
  if (!items.length) return null
  return {
    type: 'list',
    ordered: items[0].ordered,
    items: items.map((it) => ({
      nodes: it.nodes,
      children: it.children.length ? itemsToListBlock(it.children) : null,
    })),
  }
}

function parseList(lines, start) {
  let i = start
  const firstMeta = listItemMeta(lines[i])
  const baseIndent = firstMeta ? firstMeta.indent : 0
  const region = []
  while (i < lines.length) {
    const line = lines[i]
    if (/^\s*([-*+]|\d+\.)\s+/.test(line)) { region.push(line); i++; continue }
    if (!line.trim()) {
      // Look ahead past blank lines
      let j = i + 1
      while (j < lines.length && !lines[j].trim()) j++
      if (j < lines.length && /^\s*([-*+]|\d+\.)\s+/.test(lines[j])) {
        const m = listItemMeta(lines[j])
        // Continue only if the next item is nested (deeper) — otherwise a new
        // list starts (e.g. a bulleted list followed by a numbered one).
        if (m && m.indent > baseIndent) { i++; continue }
      }
      break
    }
    if (/^\s+\S/.test(line) && indentOf(line) > baseIndent) { region.push(line); i++; continue }
    break
  }
  return { block: itemsToListBlock(buildItems(region)), next: i }
}

function parseMarkdown(md) {
  let text = md || ''
  // Normalize CRLF/CR -> LF. Without this, headings/HR/frontmatter regexes
  // that anchor on end-of-line fail on `\r`, and the paragraph branch can
  // detect a heading as a block-start without advancing `i` -> infinite loop.
  text = text.replace(/\r\n/g, '\n').replace(/\r/g, '\n')
  const fm = text.match(/^---\n[\s\S]*?\n---\n?/)
  if (fm) text = text.slice(fm[0].length)

  const lines = text.split('\n')
  const blocks = []
  let i = 0
  let _guard = 0
  while (i < lines.length) {
    if (++_guard > lines.length * 20 + 1000) {
      throw new Error('MARKDOWN_PARSE_GUARD at line ' + i + ': ' + JSON.stringify(lines[i]))
    }
    const line = lines[i]
    if (!line.trim()) { i++; continue }

    // Fenced code block
    if (/^\s*```/.test(line)) {
      const lang = line.replace(/^\s*```/, '').trim()
      const buf = []
      i++
      while (i < lines.length && !/^\s*```/.test(lines[i])) { buf.push(lines[i]); i++ }
      i++
      blocks.push({ type: 'code', lang, text: buf.join('\n') })
      continue
    }

    // Heading
    const hm = line.match(/^(#{1,6})\s+(.*)$/)
    if (hm) {
      blocks.push({ type: 'heading', level: hm[1].length, nodes: parseInline(hm[2].trim()) })
      i++
      continue
    }

    // Horizontal rule
    if (/^\s*([-*_])\1\1+\s*$/.test(line)) {
      blocks.push({ type: 'hr' })
      i++
      continue
    }

    // Blockquote (recursively parse inner content)
    if (/^\s*>/.test(line)) {
      const buf = []
      while (i < lines.length && /^\s*>/.test(lines[i])) {
        buf.push(lines[i].replace(/^\s*>\s?/, ''))
        i++
      }
      blocks.push({ type: 'blockquote', blocks: parseMarkdown(buf.join('\n')) })
      continue
    }

    // GFM table
    if (/^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length && /^\s*\|?[\s:-]+\|/.test(lines[i + 1])) {
      const headerCells = splitRow(line)
      const aligns = splitRow(lines[i + 1]).map((c) => {
        const t = c.trim()
        if (t.startsWith(':') && t.endsWith(':')) return 'center'
        if (t.endsWith(':')) return 'right'
        if (t.startsWith(':')) return 'left'
        return ''
      })
      i += 2
      const rows = []
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) {
        rows.push(splitRow(lines[i]).map((c) => parseInline(c.trim())))
        i++
      }
      blocks.push({
        type: 'table',
        headers: headerCells.map((c) => parseInline(c.trim())),
        rows,
        aligns,
      })
      continue
    }

    // List
    if (/^\s*([-*+]|\d+\.)\s+/.test(line)) {
      const r = parseList(lines, i)
      if (r.block) blocks.push(r.block)
      i = r.next
      continue
    }

    // Standalone image line
    const imgm = line.match(/^\s*!\[([^\]]*)\]\(([^)]+)\)\s*$/)
    if (imgm) {
      blocks.push({ type: 'image', alt: imgm[1], src: imgm[2] })
      i++
      continue
    }

    // Paragraph
    const buf = []
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^\s*```/.test(lines[i]) &&
      !/^(#{1,6})\s+/.test(lines[i]) &&
      !/^\s*>/.test(lines[i]) &&
      !/^\s*([-*+]|\d+\.)\s+/.test(lines[i]) &&
      !/^\s*([-*_])\1\1+\s*$/.test(lines[i]) &&
      !/^\s*\|.*\|\s*$/.test(lines[i]) &&
      !/^\s*!\[([^\]]*)\]\(([^)]+)\)\s*$/.test(lines[i])
    ) {
      buf.push(lines[i])
      i++
    }
    // Safety: never let the parser get stuck on a line it cannot classify.
    if (buf.length === 0) { buf.push(lines[i]); i++ }
    blocks.push({ type: 'paragraph', nodes: parseInline(buf.join('\n')) })
  }
  return blocks
}

export { parseMarkdown, parseInline }
