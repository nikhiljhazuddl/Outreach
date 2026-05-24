import { Loader2 } from 'lucide-react'
import clsx from 'clsx'

export default function LoadingSpinner({ fullscreen = false, label }) {
  const wrapper = fullscreen
    ? 'fixed inset-0 flex flex-col items-center justify-center bg-zuddl-light'
    : 'flex flex-col items-center justify-center py-12'
  return (
    <div className={wrapper}>
      <Loader2 className="animate-spin text-zuddl-accent1" size={32} strokeWidth={2} />
      {label && <p className="mt-3 text-sm text-zuddl-gray">{label}</p>}
    </div>
  )
}
