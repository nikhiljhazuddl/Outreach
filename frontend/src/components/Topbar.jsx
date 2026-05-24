export default function Topbar({ title, subtitle, right }) {
  return (
    <header className="flex items-center justify-between px-8 py-5 border-b border-zuddl-border bg-white/50 backdrop-blur">
      <div>
        <h1 className="font-heading font-semibold text-2xl text-zuddl-primary">{title}</h1>
        {subtitle && <p className="text-sm text-zuddl-gray mt-1">{subtitle}</p>}
      </div>
      <div className="flex items-center gap-3">{right}</div>
    </header>
  )
}
