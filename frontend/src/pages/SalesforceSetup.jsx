import Topbar from '../components/Topbar.jsx'
import EmptyState from '../components/EmptyState.jsx'
import { Link2 } from 'lucide-react'

// The /api/salesforce/* endpoints land in Phase 4. This page is a placeholder
// so the route exists in nav and the UX can be wired up once the backend is in.
export default function SalesforceSetup() {
  return (
    <>
      <Topbar
        title="Salesforce"
        subtitle="Connect a Salesforce org so lead ownership routes outreach to the right user"
      />
      <div className="p-8">
        <EmptyState
          icon={Link2}
          title="Salesforce integration coming soon"
          body="Once enabled, this page handles OAuth connection, owner → LinkedIn mapping, and sync interval. Available in Phase 4."
        />
      </div>
    </>
  )
}
