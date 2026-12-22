import { createRoot } from 'react-dom/client'
import { App } from './App'
import { WorkspaceLogin } from './components/WorkspaceLogin'
import './styles.css'

createRoot(document.getElementById('root')!).render(<WorkspaceLogin><App /></WorkspaceLogin>)
