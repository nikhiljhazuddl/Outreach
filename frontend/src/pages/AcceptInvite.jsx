import EmptyState from '../components/EmptyState.jsx'
import { Mail } from 'lucide-react'

// Backend invite flow is part of Phase 6 governance work. UI placeholder so the
// route exists for the invite link format.
export default function AcceptInvite() {
  return (
    <div className="min-h-screen flex items-center justify-center px-4">
      <div className="w-full max-w-md">
        <EmptyState
          icon={Mail}
          title="Invitations coming soon"
          body="Account invitations are landing in a future release. For now, ask an admin to create your account directly."
        />
      </div>
    </div>
  )
}
