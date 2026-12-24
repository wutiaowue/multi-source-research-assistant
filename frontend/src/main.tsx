import { createRoot } from 'react-dom/client'
import { App } from './App'
import { WorkspaceLogin } from './components/WorkspaceLogin'
import { syncThemeColor } from './hooks/useTheme'
import './styles.css'
import './components/DailyNews.css'
import './components/WorkbenchDialog.css'

syncThemeColor()
createRoot(document.getElementById('root')!).render(<WorkspaceLogin><App /></WorkspaceLogin>)
