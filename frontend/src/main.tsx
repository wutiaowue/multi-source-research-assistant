import { createRoot } from 'react-dom/client'
import { App } from './App'
import { WorkspaceLogin } from './components/WorkspaceLogin'
import { syncThemeColor } from './hooks/useTheme'
import './styles.css'

syncThemeColor()
createRoot(document.getElementById('root')!).render(<WorkspaceLogin><App /></WorkspaceLogin>)
