import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Check } from 'lucide-react'
import clsx from 'clsx'
import { api } from '../api/client.js'

const STEPS = ['Connect LinkedIn', 'Create campaign', 'Launch']

function Stepper({ current }) {
  return (
    <ol className="flex items-center justify-between mb-8">
      {STEPS.map((label, i) => {
        const active = i === current
        const done = i < current
        return (
          <li key={label} className="flex items-center gap-2 text-sm">
            <span
              className={clsx(
                'h-7 w-7 rounded-full flex items-center justify-center font-heading text-xs font-semibold',
                done && 'bg-zuddl-accent1 text-white',
                active && 'bg-zuddl-primary text-white',
                !active && !done && 'bg-white border border-zuddl-border text-zuddl-gray',
              )}
            >
              {done ? <Check size={14} /> : i + 1}
            </span>
            <span className={clsx(active ? 'text-zuddl-primary font-medium' : 'text-zuddl-gray')}>
              {label}
            </span>
            {i < STEPS.length - 1 && <span className="w-8 h-px bg-zuddl-border mx-2" />}
          </li>
        )
      })}
    </ol>
  )
}

export default function Onboarding() {
  const navigate = useNavigate()
  const [step, setStep] = useState(0)
  const [profile, setProfile] = useState(null)
  const [campaign, setCampaign] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  const { data: orgs } = useQuery({
    queryKey: ['organizations'],
    queryFn: () => api.get('/organizations/').then((r) => r.data),
  })
  const myOrg = orgs?.results?.[0]

  const submitProfile = async (e) => {
    e.preventDefault()
    setError(null); setBusy(true)
    const fd = new FormData(e.currentTarget)
    if (!fd.get('legal_accepted')) {
      setError('You must accept the legal notice to continue.')
      setBusy(false); return
    }
    try {
      const { data } = await api.post('/linkedin-profiles/', {
        organization: myOrg?.id,
        linkedin_username: fd.get('linkedin_username'),
        linkedin_password: fd.get('linkedin_password'),
        legal_accepted: true,
      })
      setProfile(data); setStep(1)
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to save LinkedIn account.')
    } finally { setBusy(false) }
  }

  const submitCampaign = async (e) => {
    e.preventDefault()
    setError(null); setBusy(true)
    const fd = new FormData(e.currentTarget)
    try {
      const { data } = await api.post('/campaigns/', {
        organization: myOrg?.id,
        name: fd.get('name'),
        product_docs: fd.get('product_docs'),
        campaign_objective: fd.get('campaign_objective'),
        booking_link: fd.get('booking_link'),
      })
      setCampaign(data); setStep(2)
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to create campaign.')
    } finally { setBusy(false) }
  }

  const finish = async () => {
    setBusy(true)
    try {
      if (profile?.id) {
        await api.post(`/linkedin-profiles/${profile.id}/start/`)
      }
      navigate('/dashboard', { replace: true })
    } finally { setBusy(false) }
  }

  return (
    <div className="min-h-screen flex items-center justify-center px-4 py-8">
      <div className="w-full max-w-2xl">
        <div className="text-center mb-6">
          <div className="font-heading font-extrabold text-zuddl-primary text-3xl">
            zuddl<span className="text-zuddl-accent2">.</span>
          </div>
        </div>
        <div className="card">
          <Stepper current={step} />

          {step === 0 && (
            <form onSubmit={submitProfile} className="space-y-4">
              <h2 className="font-heading font-semibold text-xl">Connect your LinkedIn</h2>
              <div>
                <label className="label">LinkedIn email</label>
                <input className="input" name="linkedin_username" type="email" required />
              </div>
              <div>
                <label className="label">LinkedIn password</label>
                <input className="input" name="linkedin_password" type="password" required />
              </div>
              <div className="rounded-lg bg-amber-50 border border-amber-200 p-3 text-sm text-amber-800">
                Credentials are stored securely and used only to authenticate your browser
                session. They never leave your organization's instance.
              </div>
              <label className="flex items-start gap-2 text-sm">
                <input type="checkbox" name="legal_accepted" className="mt-1" />
                <span>I accept the legal notice — I'm responsible for usage of my LinkedIn account.</span>
              </label>
              {error && <div className="text-sm text-zuddl-error">{error}</div>}
              <button className="btn-primary w-full" type="submit" disabled={busy}>
                {busy ? 'Saving…' : 'Continue'}
              </button>
            </form>
          )}

          {step === 1 && (
            <form onSubmit={submitCampaign} className="space-y-4">
              <h2 className="font-heading font-semibold text-xl">Create your first campaign</h2>
              <div>
                <label className="label">Campaign name</label>
                <input className="input" name="name" required />
              </div>
              <div>
                <label className="label">Product / company description</label>
                <textarea className="input" name="product_docs" rows={6} required />
                <p className="helper">The more detail, the better the AI qualifies leads.</p>
              </div>
              <div>
                <label className="label">Target audience / ICP</label>
                <textarea className="input" name="campaign_objective" rows={3} required />
              </div>
              <div>
                <label className="label">Booking link</label>
                <input className="input" name="booking_link" type="url" placeholder="https://cal.com/you/15min" />
              </div>
              {error && <div className="text-sm text-zuddl-error">{error}</div>}
              <button className="btn-primary w-full" type="submit" disabled={busy}>
                {busy ? 'Creating…' : 'Continue'}
              </button>
            </form>
          )}

          {step === 2 && (
            <div className="space-y-4">
              <h2 className="font-heading font-semibold text-xl">You're all set</h2>
              <div className="rounded-lg bg-zuddl-light p-4 space-y-1 text-sm">
                <div><span className="text-zuddl-gray">LinkedIn account:</span> {profile?.linkedin_username}</div>
                <div><span className="text-zuddl-gray">Campaign:</span> {campaign?.name}</div>
              </div>
              <button className="btn-primary w-full" onClick={finish} disabled={busy}>
                {busy ? 'Starting…' : 'Start automation'}
              </button>
              <button className="btn-secondary w-full" onClick={() => navigate('/dashboard')}>
                I'll do this later
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
