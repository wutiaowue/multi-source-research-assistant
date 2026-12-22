import { Component, type ReactNode } from 'react'

type Props = {
  children: ReactNode
  resetKey?: unknown
  fallback: (retry: () => void) => ReactNode
}

type State = { failed: boolean; resetKey: unknown }

export class ErrorBoundary extends Component<Props, State> {
  state: State = { failed: false, resetKey: this.props.resetKey }

  static getDerivedStateFromProps({ resetKey }: Props, current: State): Partial<State> | null {
    return Object.is(resetKey, current.resetKey) ? null : { failed: false, resetKey }
  }

  static getDerivedStateFromError(): Partial<State> {
    return { failed: true }
  }

  retry = () => this.setState({ failed: false })

  render() {
    return this.state.failed ? this.props.fallback(this.retry) : this.props.children
  }
}
