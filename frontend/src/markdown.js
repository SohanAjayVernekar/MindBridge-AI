import MarkdownIt from 'markdown-it'
import { katex } from '@mdit/plugin-katex'
import hljs from 'highlight.js/lib/core'
import bash from 'highlight.js/lib/languages/bash'
import cpp from 'highlight.js/lib/languages/cpp'
import csharp from 'highlight.js/lib/languages/csharp'
import css from 'highlight.js/lib/languages/css'
import go from 'highlight.js/lib/languages/go'
import java from 'highlight.js/lib/languages/java'
import javascript from 'highlight.js/lib/languages/javascript'
import json from 'highlight.js/lib/languages/json'
import markdown from 'highlight.js/lib/languages/markdown'
import php from 'highlight.js/lib/languages/php'
import plaintext from 'highlight.js/lib/languages/plaintext'
import python from 'highlight.js/lib/languages/python'
import ruby from 'highlight.js/lib/languages/ruby'
import rust from 'highlight.js/lib/languages/rust'
import sql from 'highlight.js/lib/languages/sql'
import typescript from 'highlight.js/lib/languages/typescript'
import xml from 'highlight.js/lib/languages/xml'
import yaml from 'highlight.js/lib/languages/yaml'
import 'highlight.js/styles/github-dark.css'
import 'katex/dist/katex.min.css'

const common = { bash, cpp, csharp, css, go, java, javascript, json, markdown, php, plaintext, python, ruby, rust, sql, typescript, xml, yaml }
for (const [name, language] of Object.entries(common)) hljs.registerLanguage(name, language)

// Keep existing syntax coverage for less common languages without bundling every
// grammar into the initial JavaScript.
let allLanguages
let loadingLanguages

const md = new MarkdownIt({
  html: false,
  breaks: true,
  linkify: true,
  highlight(code, language) {
    const highlighter = allLanguages || hljs
    if (!highlighter.getLanguage(language)) return ''
    return highlighter.highlight(code, { language, ignoreIllegals: true }).value
  },
})
md.disable('image')
md.use(katex, { trust: false, throwOnError: false, maxExpand: 100, maxSize: 20 })

const fence = md.renderer.rules.fence
md.renderer.rules.fence = (tokens, index, options, env, renderer) => {
  const language = tokens[index].info.trim().split(/\s+/)[0].toLowerCase()
  const label = md.utils.escapeHtml(language || 'Code')
  return `
    <div class="code-container" data-language="${label}">
      <div class="code-header">
        <span>${label}</span>
        <div class="code-actions">
          ${language === 'mermaid' ? '<button type="button" data-code-action="diagram">Render diagram</button>' : ''}
          <button type="button" data-code-action="copy">Copy code</button>
          <button type="button" data-code-action="fullscreen">Full screen</button>
          <button type="button" data-code-action="download">Download code</button>
        </div>
      </div>
      ${fence(tokens, index, options, env, renderer)}
    </div>
  `
}

md.renderer.rules.table_open = () => '<div class="markdown-table" tabindex="0" role="region" aria-label="Scrollable table"><table>'
md.renderer.rules.table_close = () => '</table></div>'

export function renderMarkdown(content, complete, reload) {
  const tokens = md.parse(content || '', {})
  const missingLanguage = token => {
    const language = token.info.trim().split(/\s+/)[0].toLowerCase()
    return token.type === 'fence' && language && language !== 'mermaid' && !hljs.getLanguage(language)
  }
  if (complete && !allLanguages && tokens.some(missingLanguage)) {
    loadingLanguages ??= import('highlight.js').then(module => { allLanguages = module.default })
    loadingLanguages.then(reload).catch(() => {})
  }
  return md.renderer.render(tokens, md.options, {})
}
