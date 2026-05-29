import { useEffect, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import Topbar from '../components/Topbar.jsx'
import LoadingSpinner from '../components/LoadingSpinner.jsx'
import StatusBadge from '../components/StatusBadge.jsx'
import { api } from '../api/client.js'
import { useAuth } from '../auth/AuthContext.jsx'

const TABS = ['LinkedIn', 'Rate limits', 'Profile', 'Password']

export default function Settings() {
  const [tab, setTab] = useState('LinkedIn')
  return (
    <>
      <Topbar title="Settings" />
      <div className="px-8 pt-4">
        <div className="flex gap-1 border-b border-zuddl-border">
          {TABS.map((t) => (
            <button
              key={t}
              onClick={() => setTab(t)}
              className={clsx(
                'px-4 py-2 text-sm font-medium border-b-2 transition-colors',
                tab === t
                  ? 'border-zuddl-accent1 text-zuddl-primary'
                  : 'border-transparent text-zuddl-gray hover:text-zuddl-primary',
              )}
            >
              {t}
            </button>
          ))}
        </div>
      </div>
      <div className="p-8 max-w-2xl">
        {tab === 'LinkedIn' && <LinkedInTab />}
        {tab === 'Rate limits' && <RateLimitsTab />}
        {tab === 'Profile' && <ProfileTab />}
        {tab === 'Password' && <PasswordTab />}
      </div>
    </>
  )
}

function useMyProfile() {
  return useQuery({
    queryKey: ['my-linkedin-profile'],
    queryFn: () => api.get('/linkedin-profiles/').then((r) => r.data?.results?.[0]),
    refetchInterval: 8000, // auto-refresh every 8s so status stays live
  })
}

function LinkedInTab() {
  const { data: profile, isLoading } = useMyProfile()
  const qc = useQueryClient()
  const [otp, setOtp] = useState('')
  const [otpError, setOtpError] = useState(null)

  const start = useMutation({
    mutationFn: () => api.post(`/linkedin-profiles/${profile.id}/start/`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['my-linkedin-profile'] }),
  })
  const pause = useMutation({
    mutationFn: () => api.post(`/linkedin-profiles/${profile.id}/pause/`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['my-linkedin-profile'] }),
  })
  const submitOtp = useMutation({
    mutationFn: () => api.post(`/linkedin-profiles/${profile.id}/submit_otp/`, { otp }),
    onSuccess: () => {
      setOtp('')
      setOtpError(null)
      qc.invalidateQueries({ queryKey: ['my-linkedin-profile'] })
    },
    onError: (e) => setOtpError(e.response?.data?.otp?.[0] || 'Failed to submit OTP.'),
  })

  if (isLoading) return <LoadingSpinner />
  if (!profile) return <div className="text-sm text-zuddl-gray">No LinkedIn account connected yet.</div>

  const needsOtp = profile.daemon_status === 'otp_required'

  return (
    <div className="space-y-4">
      {needsOtp && (
        <div className="card border-yellow-400 bg-yellow-50 space-y-3">
          <div className="flex items-center gap-2">
            <span className="text-yellow-600 text-lg">⚠️</span>
            <div>
              <div className="font-semibold text-yellow-800">LinkedIn verification required</div>
              <div className="text-sm text-yellow-700">LinkedIn sent a one-time code to your email or phone. Enter it below to continue.</div>
            </div>
          </div>
          <div className="flex gap-2">
            <input
              className="input max-w-[160px] font-mono tracking-widest text-center text-lg"
              placeholder="123456"
              value={otp}
              maxLength={8}
              onChange={(e) => setOtp(e.target.value.replace(/\D/g, ''))}
              onKeyDown={(e) => e.key === 'Enter' && otp && submitOtp.mutate()}
              autoFocus
            />
            <button
              className="btn-primary"
              onClick={() => submitOtp.mutate()}
              disabled={!otp || submitOtp.isPending}
            >
              {submitOtp.isPending ? 'Submitting…' : 'Submit OTP'}
            </button>
          </div>
          {otpError && <div className="text-sm text-zuddl-error">{otpError}</div>}
          {submitOtp.isSuccess && <div className="text-sm text-green-600">OTP submitted — automation resuming…</div>}
        </div>
      )}
      <div className="card space-y-4">
        <div className="flex items-start justify-between">
          <div>
            <div className="text-zuddl-gray text-sm">LinkedIn email</div>
            <div className="font-medium text-zuddl-primary">{profile.linkedin_username}</div>
          </div>
          <StatusBadge status={profile.daemon_status} dot={profile.daemon_status === 'running'}>
            {needsOtp ? 'OTP required' : profile.daemon_status}
          </StatusBadge>
        </div>
        <div className="flex gap-3">
          {profile.is_active ? (
            <button className="btn-secondary" onClick={() => pause.mutate()} disabled={pause.isPending}>
              Pause automation
            </button>
          ) : (
            <button className="btn-primary" onClick={() => start.mutate()} disabled={start.isPending}>
              Start automation
            </button>
          )}
        </div>
      </div>
    </div>
  )
}

function RateLimitsTab() {
  const { data: profile, isLoading } = useMyProfile()
  const qc = useQueryClient()
  const [form, setForm] = useState(null)
  useEffect(() => { if (profile) setForm({
    connect_daily_limit: profile.connect_daily_limit,
    connect_weekly_limit: profile.connect_weekly_limit,
    follow_up_daily_limit: profile.follow_up_daily_limit,
  })}, [profile])

  const save = useMutation({
    mutationFn: (payload) => api.patch(`/linkedin-profiles/${profile.id}/`, payload),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['my-linkedin-profile'] }),
  })
  if (isLoading || !form) return <LoadingSpinner />

  const onChange = (k) => (e) => setForm({ ...form, [k]: Number(e.target.value) })
  return (
    <form
      onSubmit={(e) => { e.preventDefault(); save.mutate(form) }}
      className="card space-y-4"
    >
      <Field label="Connect daily limit" value={form.connect_daily_limit} onChange={onChange('connect_daily_limit')} />
      <Field label="Connect weekly limit" value={form.connect_weekly_limit} onChange={onChange('connect_weekly_limit')} />
      <Field label="Follow-up daily limit" value={form.follow_up_daily_limit} onChange={onChange('follow_up_daily_limit')} />
      <p className="helper">LinkedIn typically caps free accounts at ~100 connects/week. Stay under to avoid throttling.</p>
      <button className="btn-primary" disabled={save.isPending}>
        {save.isPending ? 'Saving…' : 'Save'}
      </button>
      {save.isSuccess && <div className="text-sm text-zuddl-success">Saved.</div>}
    </form>
  )
}

function Field({ label, value, onChange }) {
  return (
    <div>
      <label className="label">{label}</label>
      <input className="input" type="number" min={0} value={value} onChange={onChange} />
    </div>
  )
}

function ProfileTab() {
  const { user } = useAuth()
  return (
    <div className="card space-y-3 text-sm">
      <Row label="Username" value={user?.username} />
      <Row label="Email" value={user?.email || '—'} />
      <Row label="Name" value={[user?.first_name, user?.last_name].filter(Boolean).join(' ') || '—'} />
      <p className="helper">Profile editing is read-only for now; coming in a future release.</p>
    </div>
  )
}

function Row({ label, value }) {
  return (
    <div className="flex justify-between">
      <span className="text-zuddl-gray">{label}</span>
      <span className="text-zuddl-primary">{value}</span>
    </div>
  )
}

function PasswordTab() {
  const [form, setForm] = useState({ current_password: '', new_password: '', confirm_password: '' })
  const [error, setError] = useState(null)
  const [success, setSuccess] = useState(false)
  const [busy, setBusy] = useState(false)

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError(null); setSuccess(false)
    if (form.new_password !== form.confirm_password) {
      setError('New passwords do not match.'); return
    }
    if (form.new_password.length < 8) {
      setError('New password must be at least 8 characters.'); return
    }
    setBusy(true)
    try {
      await api.post('/users/change_password/', {
        current_password: form.current_password,
        new_password: form.new_password,
      })
      setSuccess(true)
      setForm({ current_password: '', new_password: '', confirm_password: '' })
    } catch (err) {
      setError(err.response?.data?.detail || err.response?.data?.current_password?.[0] || 'Failed to change password.')
    } finally { setBusy(false) }
  }

  return (
    <form onSubmit={handleSubmit} className="card space-y-4">
      <h2 className="font-heading font-semibold text-lg">Change password</h2>
      <div>
        <label className="label">Current password</label>
        <input
          className="input" type="password" required
          value={form.current_password}
          onChange={(e) => setForm({ ...form, current_password: e.target.value })}
        />
      </div>
      <div>
        <label className="label">New password</label>
        <input
          className="input" type="password" required minLength={8}
          value={form.new_password}
          onChange={(e) => setForm({ ...form, new_password: e.target.value })}
        />
      </div>
      <div>
        <label className="label">Confirm new password</label>
        <input
          className="input" type="password" required minLength={8}
          value={form.confirm_password}
          onChange={(e) => setForm({ ...form, confirm_password: e.target.value })}
        />
      </div>
      {error && <div className="text-sm text-zuddl-error">{error}</div>}
      {success && <div className="text-sm text-green-600">Password changed successfully.</div>}
      <button className="btn-primary" disabled={busy}>
        {busy ? 'Saving…' : 'Change password'}
      </button>
    </form>
  )
}
