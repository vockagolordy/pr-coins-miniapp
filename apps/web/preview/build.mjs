import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { build } from 'vite'

const root = fileURLToPath(new URL('../', import.meta.url))
const destination = resolve(process.argv[2] ?? resolve(root, 'preview/dist/index.html'))
const result = await build({
  root,
  mode: 'participant-preview',
  base: './',
  build: { write: false, assetsInlineLimit: () => true },
})
const output = result.output
const script = output.find((asset) => asset.type === 'chunk' && asset.isEntry)
const css = output.find((asset) => asset.fileName.endsWith('.css'))
if (!script || !css) throw new Error('Missing participant preview assets')
const mock = await readFile(new URL('./participant.js', import.meta.url), 'utf8')
const program = JSON.parse(await readFile(new URL('../../../packages/db/forum_program.json', import.meta.url), 'utf8'))
const rates = JSON.parse(await readFile(new URL('../../../packages/db/forum_rewards.json', import.meta.url), 'utf8'))
const preview = `(${mock})(${JSON.stringify(program)}, ${JSON.stringify(rates)})`
const licenses = await Promise.all(['Onder-license.txt', 'Rubik-OFL.txt', 'Spectral-OFL.txt'].map(
  (name) => readFile(resolve(root, 'public/font-licenses/', name), 'utf8'),
))
const safeScript = (source) => source.replace(/<\/script/gi, '<\\/script')
await mkdir(dirname(destination), { recursive: true })
await writeFile(destination, `<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#7200A3"><title>Мои коины · PRКИТ 2026 · Демоверсия</title><style>${css.source}</style></head>
<body><div id="root"></div><script>${safeScript(preview)}</script><script type="module">${safeScript(script.code)}</script>
<script type="text/plain" id="font-licenses">${licenses.join('\n\n')}</script></body></html>\n`)
console.log(destination)
