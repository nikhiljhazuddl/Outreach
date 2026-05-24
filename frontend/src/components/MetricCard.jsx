import clsx from 'clsx'
import { ArrowUp, ArrowDown } from 'lucide-react'

export default function MetricCard({ label, value, trend, hint }) {
  const trendUp = trend !== undefined && trend >= 0
  return (
    <div className="card">
      <p className="text-sm text-zuddl-gray">{label}</p>
      <div className="mt-2 flex items-baseline gap-3">
        <span className="font-heading font-bold text-3xl text-zuddl-primary">{value}</span>
        {trend !== undefined && (
          <span
            className={clsx(
              'flex items-center text-xs font-medium',
              trendUp ? 'text-zuddl-success' : 'text-zuddl-error',
            )}
          >
            {trendUp ? <ArrowUp size={12} /> : <ArrowDown size={12} />}
            {Math.abs(trend)}%
          </span>
        )}
      </div>
      {hint && <p className="helper mt-2">{hint}</p>}
    </div>
  )
}
