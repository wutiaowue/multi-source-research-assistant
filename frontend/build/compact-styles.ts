import { globSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import type { LightningCSSOptions, UserConfig } from 'vite'

const src = fileURLToPath(new URL('../src/', import.meta.url))
// Prefer a small alphabet so repeated identifiers share more bytes in gzip.
const letters = 'abcdefghijklmnopqr'
const alphabet = `${letters}0123456789`

function identifier(index: number): string {
  if (index < letters.length) return letters[index]
  const suffix = index - letters.length
  return identifier(Math.floor(suffix / alphabet.length)) + alphabet[suffix % alphabet.length]
}

function aliases(source: string, pattern: RegExp, prefix: string) {
  const counts = new Map<string, number>()
  for (const [name] of source.matchAll(pattern)) counts.set(name, (counts.get(name) ?? 0) + 1)
  const weight = (name: string, count: number) => prefix ? count : name.length + 2 * count
  const names = [...counts].sort(([a, aCount], [b, bCount]) => weight(b, bCount) - weight(a, aCount) || (a < b ? -1 : 1))
  const used = new Set(names)
  let index = 0
  return Object.fromEntries(names.map(([name]) => {
    let alias: string
    do alias = prefix + identifier(index++)
    while (used.has(alias))
    return [name, alias]
  })) as Record<string, string>
}

type Visitor = Exclude<NonNullable<LightningCSSOptions['visitor']>, (...args: never[]) => unknown>
type Selector = Parameters<NonNullable<Visitor['Selector']>>[0]

export function compactStyles(): UserConfig {
  const source = globSync('**/*.css', { cwd: src }).sort()
    .map((path) => readFileSync(join(src, path), 'utf8')).join('\n')
  const classes = aliases(source, /(?<=\.)[a-z_][\w-]*/g, '')
  const variables = aliases(source, /--[a-z][\w-]*/g, '--')

  function compactSelector(selector: Selector): Selector {
    for (const part of selector) {
      if (part.type === 'class' && Object.hasOwn(classes, part.name)) part.name = classes[part.name]
      if (part.type !== 'pseudo-class') continue
      if (part.kind === 'host') {
        if (part.selectors) compactSelector(part.selectors)
      } else if ('selectors' in part) {
        part.selectors.forEach(compactSelector)
      }
      if ('of' in part) part.of?.forEach(compactSelector)
    }
    return selector
  }

  return {
    build: { cssCodeSplit: false },
    css: {
      transformer: 'lightningcss',
      lightningcss: {
        // Vite applies the configured browser targets when minifying the combined stylesheet.
        targets: {},
        visitor: {
          Selector: compactSelector,
          DashedIdent: (name) => Object.hasOwn(variables, name) ? variables[name] : name,
        },
      },
    },
    define: { __STYLE_CLASSES__: classes, __STYLE_VARIABLES__: variables },
    oxc: { jsx: { importSource: '@workbench' } },
    resolve: { alias: { '@workbench/jsx-runtime': fileURLToPath(new URL('../src/lib/style-jsx.ts', import.meta.url)) } },
  }
}
