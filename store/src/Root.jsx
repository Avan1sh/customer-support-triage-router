import { Navigate, Routes, Route } from 'react-router-dom'
import App from './App.jsx'
import AgentArea from './AgentArea.jsx'
import { WORKSPACE_ONLY } from './api.js'
import Dashboard from './Dashboard.jsx'
import Workspace from './Workspace.jsx'

// The customer storefront ("/"), and two pages for signed-in support agents.
export default function Root() {
  return (
    <Routes>
      <Route path="/" element={WORKSPACE_ONLY ? <Navigate to="/workspace" replace /> : <App />} />
      <Route path="/workspace" element={<AgentArea page={Workspace} />} />
      <Route path="/workspace/:ticketId" element={<AgentArea page={Workspace} />} />
      <Route path="/dashboard" element={<AgentArea page={Dashboard} />} />
    </Routes>
  )
}
