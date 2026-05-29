import clsx from 'clsx'

const TONES = {
  success: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  warning: 'bg-amber-50 text-amber-700 border-amber-200',
  error: 'bg-rose-50 text-rose-700 border-rose-200',
  purple: 'bg-violet-50 text-violet-700 border-violet-200',
  neutral: 'bg-slate-50 text-slate-700 border-slate-200',
}

const STATE_TONE = {
  running: 'success',
  idle: 'neutral',
  paused: 'warning',
  error: 'error',
  CONNECTED: 'success',
  COMPLETED: 'success',
  QUALIFIED: 'purple',
  READY_TO_CONNECT: 'purple',
  PENDING: 'warning',
  FAILED: 'neutral',
  admin: 'purple',
  manager: 'purple',
  operator: 'neutral',
  viewer: 'neutral',
}

export default function StatusBadge({ status, tone, children, dot = false }) {
  const resolvedTone = tone || STATE_TONE[status] || 'neutral'
  return (
    <span
      className={clsx(
        'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium',
        TONES[resolvedTone],
      )}
    >
      {dot && <span className="h-1.5 w-1.5 rounded-full bg-current animate-pulse" />}
      {children || status}
    </span>
  )
}
