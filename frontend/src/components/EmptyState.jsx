export default function EmptyState({ icon: Icon, title, body, action }) {
  return (
    <div className="card flex flex-col items-center text-center py-12">
      {Icon && (
        <div className="rounded-full bg-zuddl-light p-4 mb-4 text-zuddl-accent1">
          <Icon size={32} strokeWidth={1.5} />
        </div>
      )}
      <h3 className="font-heading font-semibold text-xl text-zuddl-primary">{title}</h3>
      {body && <p className="text-sm text-zuddl-gray mt-2 max-w-md">{body}</p>}
      {action && <div className="mt-6">{action}</div>}
    </div>
  )
}
