import { Routes, Route } from 'react-router-dom'
import App from './App.jsx'
import AgentArea from './AgentArea.jsx'
import Dashboard from './Dashboard.jsx'
import Workspace from './Workspace.jsx'

// The customer storefront ("/"), and two pages for signed-in support agents.
export default function Root() {
  return (
    <Routes>
      <Route path="/" element={<App />} />
      <Route path="/workspace" element={<AgentArea page={Workspace} />} />
      <Route path="/workspace/:ticketId" element={<AgentArea page={Workspace} />} />
      <Route path="/dashboard" element={<AgentArea page={Dashboard} />} />
    </Routes>
  )
}
