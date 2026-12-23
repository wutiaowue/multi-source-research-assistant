import { jsx as reactJsx, jsxs as reactJsxs } from 'react/jsx-runtime'
import { styleClassNames } from './style-names'

export { Fragment } from 'react/jsx-runtime'

function withClassAliases(factory: typeof reactJsx): typeof reactJsx {
  return (type, props, key) => {
    const attributes = props as { className?: unknown } | null | undefined
    const name = attributes?.className
    if (typeof type === 'string' && typeof name === 'string') {
      const className = styleClassNames(name)
      if (className !== name) props = { ...attributes, className }
    }
    return factory(type, props, key)
  }
}

export const jsx = withClassAliases(reactJsx)
export const jsxs = withClassAliases(reactJsxs)
