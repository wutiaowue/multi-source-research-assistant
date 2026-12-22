import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { demoMode, request, RequestError, workspaceSignedOut } from '../lib/api'

export function WorkspaceLogin({ children }: { children: ReactNode }) {
  const [signedIn, setSignedIn] = useState(demoMode)
  const [checking, setChecking] = useState(!demoMode)
  const [token, setToken] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    if (demoMode) return
    request('/api/session').then(() => setSignedIn(true)).catch((err: unknown) => {
      if (err instanceof RequestError && err.code === 'APP_TOKEN_MISSING') setError(err.message)
      else if (!(err instanceof RequestError && err.status === 401)) setError('无法连接工作区后端')
    }).finally(() => setChecking(false))
  }, [])

  useEffect(() => {
    if (!signedIn || demoMode) return
    function signOut() {
      setSignedIn(false)
      setError('请重新登录工作区')
    }
    window.addEventListener(workspaceSignedOut, signOut)
    return () => window.removeEventListener(workspaceSignedOut, signOut)
  }, [signedIn])

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setChecking(true)
    setError('')
    try {
      await request('/api/session', { method: 'POST', headers: { 'X-App-Token': token.trim() } })
      setToken('')
      setSignedIn(true)
    } catch (err) {
      setError(err instanceof RequestError ? err.message : '无法连接工作区后端')
    } finally {
      setChecking(false)
    }
  }

  if (signedIn) return children
  return <main className="workspace-login">
    <form onSubmit={signIn}>
      <h1>多源研报助手</h1>
      <label htmlFor="workspace-token">工作区访问令牌</label>
      <input id="workspace-token" type="password" required value={token}
        onChange={(event) => setToken(event.target.value)} />
      <button type="submit" disabled={checking}>进入工作区</button>
      {error && <p role="alert">{error}</p>}
    </form>
  </main>
}
