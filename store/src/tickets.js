export const STATUSES = ['Open', 'In Progress', 'Waiting on Customer', 'Resolved']
export const PRIORITIES = ['Critical', 'High', 'Medium', 'Low']
export const CATEGORIES = ['Billing', 'Technical', 'Account', 'Feature Request', 'Complaint']

export const PRIORITY_BADGE = {
  Critical: 'bg-red-100 text-red-800',
  High: 'bg-orange-100 text-orange-800',
  Medium: 'bg-blue-100 text-blue-800',
  Low: 'bg-green-100 text-green-800',
}

function duration(ms) {
  const minutes = Math.max(1, Math.round(ms / 60000))
  if (minutes < 60) return `${minutes}m`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return minutes % 60 ? `${hours}h ${minutes % 60}m` : `${hours}h`
  return hours % 24 ? `${Math.floor(hours / 24)}d ${hours % 24}h` : `${hours / 24}d`
}

// The deadline is for the first reply, so a reply or a resolution stops the clock.
export function sla(ticket, now) {
  if (ticket.resolved_at) return { label: 'Resolved', late: false }
  if (ticket.first_reply_at) return { label: 'Replied', late: false }
  if (!ticket.due_at) return { label: '', late: false }
  const left = new Date(ticket.due_at) - now
  return left < 0
    ? { label: `${duration(-left)} overdue`, late: true }
    : { label: `${duration(left)} left`, late: false }
}
