import { NavLink } from 'react-router-dom'
import {
  LayoutDashboard, Megaphone, Users, Settings, Link2,
  UsersRound, BarChart3, LogOut,
} from 'lucide-react'
import clsx from 'clsx'
import { useAuth } from '../auth/AuthContext.jsx'

const ITEMS_MAIN = [
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/campaigns', label: 'Campaigns', icon: Megaphone },
  { to: '/leads', label: 'Leads', icon: Users },
]
const ITEMS_SETTINGS = [
  { to: '/settings', label: 'Settings', icon: Settings },
  { to: '/settings/salesforce', label: 'Salesforce', icon: Link2 },
]
const ITEMS_ADMIN = [
  { to: '/admin/team', label: 'Team', icon: UsersRound },
  { to: '/admin/dashboard', label: 'Org Dashboard', icon: BarChart3 },
]

function NavItem({ to, label, icon: Icon }) {
  return (
    <NavLink
      to={to}
      end
      className={({ isActive }) =>
        clsx(
          'flex items-center gap-3 px-5 py-2.5 text-sm transition-colors',
          'border-l-[3px]',
          isActive
            ? 'bg-zuddl-accent1 text-white border-white'
            : 'text-zuddl-textlight border-transparent hover:bg-zuddl-accent1/30',
        )
      }
    >
      <Icon size={20} strokeWidth={1.5} />
      {label}
    </NavLink>
  )
}

function Section({ title, items }) {
  return (
    <div className="py-2">
      <div className="px-5 pb-2 text-[10px] uppercase tracking-widest text-zuddl-gray">{title}</div>
      {items.map((i) => <NavItem key={i.to} {...i} />)}
    </div>
  )
}

export default function Sidebar({ canAdmin }) {
  const { user, logout } = useAuth()
  return (
    <aside className="bg-zuddl-dark text-zuddl-textlight w-[260px] min-h-screen flex flex-col">
      <div className="px-6 py-6 border-b border-white/10">
        <div className="font-heading font-extrabold text-white text-2xl tracking-tight">
          zuddl<span className="text-zuddl-accent2">.</span>
        </div>
        <div className="text-xs text-zuddl-gray mt-1">outreach</div>
      </div>

      <nav className="flex-1 py-2">
        <Section title="Main" items={ITEMS_MAIN} />
        <Section title="Settings" items={ITEMS_SETTINGS} />
        {canAdmin && <Section title="Admin" items={ITEMS_ADMIN} />}
      </nav>

      <div className="border-t border-white/10 px-5 py-4">
        <div className="flex items-center gap-3">
          <div className="h-9 w-9 rounded-full bg-zuddl-accent1 flex items-center justify-center text-white font-heading font-semibold">
            {user?.username?.[0]?.toUpperCase() || '?'}
          </div>
          <div className="flex-1 min-w-0">
            <div className="text-sm text-white font-medium truncate">
              {user?.first_name ? `${user.first_name} ${user.last_name || ''}` : user?.username}
            </div>
            <div className="text-xs text-zuddl-gray truncate">{user?.email}</div>
          </div>
        </div>
        <button
          onClick={logout}
          className="mt-3 w-full flex items-center justify-center gap-2 text-xs text-zuddl-gray hover:text-white transition-colors"
        >
          <LogOut size={14} /> Sign out
        </button>
      </div>
    </aside>
  )
}
