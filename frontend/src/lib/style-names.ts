declare const __STYLE_CLASSES__: Record<string, string> | undefined
declare const __STYLE_VARIABLES__: Record<string, string> | undefined

const classes = typeof __STYLE_CLASSES__ === 'undefined' ? undefined : __STYLE_CLASSES__
const variables = typeof __STYLE_VARIABLES__ === 'undefined' ? undefined : __STYLE_VARIABLES__

export function styleClassNames(value: string) {
  if (!classes) return value
  return value.replace(/\S+/g, (name) => Object.hasOwn(classes, name) ? `${name} ${classes[name]}` : name)
}

export function styleVariableName(name: string) {
  return variables?.[name] ?? name
}

export function styleVariable(name: string) {
  return `var(${styleVariableName(name)})`
}
