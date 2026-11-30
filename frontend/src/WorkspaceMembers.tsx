import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { apiBaseUrl } from './api'

type Member = {
  workspace_id: string
  user_id: string
  email: string
  display_name: string
  role: string
  joined_at: string
}
type Invitation = {
  id: string
  email: string
  role: 'admin' | 'member' | 'viewer'
  expires_at: string
  created_at: string
  status: 'pending' | 'accepted' | 'expired' | 'revoked'
}

async function request(path: string, init: RequestInit = {}) {
  return fetch(`${apiBaseUrl}${path}`, {
    ...init,
    credentials: 'include',
    headers: { Accept: 'application/json', ...init.headers },
  })
}

function apiMessage(payload: unknown, fallback: string) {
  if (payload && typeof payload === 'object' && 'detail' in payload) {
    const detail = (payload as { detail?: unknown }).detail
    if (typeof detail === 'string') return detail
  }
  return fallback
}

function invitationTokenValue(value: string) {
  const input = value.trim()
  if (!input.includes('://')) return input
  try {
    const inviteUrl = new URL(input)
    const hashQuery = inviteUrl.hash.split('?')[1]
    return new URLSearchParams(hashQuery || inviteUrl.search).get('invite') || input
  } catch {
    return input
  }
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(new Date(value))
}

export default function WorkspaceMembers({
  workspaceId,
  currentUserId,
  role,
  invitationToken,
  invitationEmailConfigured,
  invitationEmailProvider,
  onAccepted,
}: {
  workspaceId: string
  currentUserId: string
  role: string
  invitationToken: string
  invitationEmailConfigured: boolean
  invitationEmailProvider: string
  onAccepted: (workspaceId: string) => void
}) {
  const [members, setMembers] = useState<Member[]>([])
  const [invitations, setInvitations] = useState<Invitation[]>([])
  const [inviteToken, setInviteToken] = useState('')
  const [acceptToken, setAcceptToken] = useState(invitationToken)
  const [inviteUrl, setInviteUrl] = useState('')
  const [message, setMessage] = useState('')
  const [busyId, setBusyId] = useState('')
  const attemptedInvitationTokens = useRef(new Set<string>())
  const isOwner = role === 'owner'
  const isManager = isOwner || role === 'admin'
  const membersEndpoint = `/api/v1/workspaces/${workspaceId}/members`

  useEffect(() => {
    let current = true
    const load = async () => {
      const response = await request(membersEndpoint)
      const payload = await response.json()
      if (!response.ok) throw new Error(apiMessage(payload, 'Could not load workspace members.'))
      if (current) setMembers(payload as Member[])
      if (isManager) {
        const inviteResponse = await request(`/api/v1/workspaces/${workspaceId}/invitations`)
        const invitePayload = await inviteResponse.json()
        if (!inviteResponse.ok) throw new Error(apiMessage(invitePayload, 'Could not load invitations.'))
        if (current) setInvitations(invitePayload as Invitation[])
      } else if (current) {
        setInvitations([])
      }
    }
    const refresh = () => {
      void load().catch((error) => {
        if (current) setMessage(error instanceof Error ? error.message : 'Could not load workspace members.')
      })
    }
    refresh()
    window.addEventListener('focus', refresh)
    return () => {
      current = false
      window.removeEventListener('focus', refresh)
    }
  }, [membersEndpoint, workspaceId, isManager])

  const acceptInvitationToken = useCallback(async (token: string, automatic: boolean) => {
    setBusyId('accept')
    setMessage(automatic ? 'Joining the workspace from your invitation…' : 'Checking invitation…')
    try {
      const response = await request('/api/v1/workspaces/invitations/accept', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token: invitationTokenValue(token) }),
      })
      const payload = await response.json()
      if (!response.ok) throw new Error(apiMessage(payload, 'Could not accept invitation.'))
      setAcceptToken('')
      setMessage(`You joined the workspace as a ${payload.role}.`)
      onAccepted(String(payload.workspace_id))
    } catch (error) {
      const detail = error instanceof Error ? error.message : 'Could not accept invitation.'
      setMessage(detail === 'Sign in with the email address that was invited'
        ? 'This invitation is for another email address. Sign out, sign in with the invited email, then open the link again.'
        : detail)
    } finally {
      setBusyId('')
    }
  }, [onAccepted])

  useEffect(() => {
    if (!invitationToken || attemptedInvitationTokens.current.has(invitationToken)) return
    attemptedInvitationTokens.current.add(invitationToken)
    void acceptInvitationToken(invitationToken, true)
  }, [acceptInvitationToken, invitationToken])

  async function createInvitation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const values = new FormData(form)
    setBusyId('invite')
    setMessage('Creating invitation…')
    try {
      const response = await request(`/api/v1/workspaces/${workspaceId}/invitations`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: String(values.get('email') || ''), role: String(values.get('role') || 'member') }),
      })
      const payload = await response.json()
      if (!response.ok) throw new Error(apiMessage(payload, 'Could not invite this member.'))
      setInviteToken(String(payload.token))
      setInviteUrl(String(payload.invitation_url || ''))
      setInvitations((current) => [{ ...payload, status: 'pending' } as Invitation, ...current])
      setMessage(invitationDeliveryMessage(payload.email_status, String(payload.email)))
      form.reset()
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Could not invite this member.')
    } finally {
      setBusyId('')
    }
  }

  function invitationDeliveryMessage(emailStatus: string, email: string) {
    if (emailStatus === 'sent') return `Invitation email was accepted for delivery to ${email}. You can also copy the link below.`
    if (emailStatus === 'failed' && invitationEmailProvider === 'descope') {
      return `Descope could not email ${email}. They can sign in to SAHAKARYA with this email and will be added automatically; you can also copy the link below.`
    }
    if (emailStatus === 'failed') return `Invitation created, but email delivery failed for ${email}. Copy and share the link below.`
    return `Invitation created for ${email}. They can sign in with this email to join automatically, or use the shareable link below.`
  }

  async function resendInvitation(invitation: Invitation) {
    setBusyId(invitation.id)
    setMessage('Creating a fresh invitation link…')
    try {
      const response = await request(`/api/v1/workspaces/${workspaceId}/invitations/${invitation.id}/resend`, { method: 'POST' })
      const payload = await response.json()
      if (!response.ok) throw new Error(apiMessage(payload, 'Could not resend invitation.'))
      setInviteToken(String(payload.token))
      setInviteUrl(String(payload.invitation_url || ''))
      setInvitations((current) => current.map((item) => item.id === invitation.id
        ? { ...item, expires_at: String(payload.expires_at), status: 'pending' }
        : item))
      setMessage(invitationDeliveryMessage(String(payload.email_status), String(payload.email)))
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Could not resend invitation.')
    } finally {
      setBusyId('')
    }
  }

  async function acceptInvitation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    await acceptInvitationToken(acceptToken, false)
  }

  async function changeRole(member: Member, nextRole: string) {
    setBusyId(member.user_id)
    setMessage('Saving member role…')
    try {
      const response = await request(`${membersEndpoint}/${member.user_id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ role: nextRole }),
      })
      const payload = await response.json()
      if (!response.ok) throw new Error(apiMessage(payload, 'Could not update member role.'))
      setMembers((current) => current.map((item) => item.user_id === member.user_id ? payload as Member : item))
      setMessage(`${member.display_name} is now a ${nextRole}.`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Could not update member role.')
    } finally {
      setBusyId('')
    }
  }

  async function removeMember(member: Member) {
    if (!window.confirm(`Remove ${member.display_name} from this workspace?`)) return
    setBusyId(member.user_id)
    setMessage('Removing workspace member…')
    try {
      const response = await request(`${membersEndpoint}/${member.user_id}`, { method: 'DELETE' })
      if (!response.ok) {
        const payload = await response.json()
        throw new Error(apiMessage(payload, 'Could not remove member.'))
      }
      setMembers((current) => current.filter((item) => item.user_id !== member.user_id))
      setMessage(`${member.display_name} was removed from this workspace.`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Could not remove member.')
    } finally {
      setBusyId('')
    }
  }

  async function revokeInvitation(invitation: Invitation) {
    setBusyId(invitation.id)
    setMessage('Revoking invitation…')
    try {
      const response = await request(`/api/v1/workspaces/${workspaceId}/invitations/${invitation.id}`, { method: 'DELETE' })
      if (!response.ok) {
        const payload = await response.json()
        throw new Error(apiMessage(payload, 'Could not revoke invitation.'))
      }
      setInvitations((current) => current.filter((item) => item.id !== invitation.id))
      setMessage(`Invitation for ${invitation.email} revoked.`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Could not revoke invitation.')
    } finally {
      setBusyId('')
    }
  }

  async function copyToken() {
    try {
      await navigator.clipboard.writeText(inviteUrl || inviteToken)
      setMessage(inviteUrl ? 'Secure invitation link copied.' : 'Invitation code copied.')
    } catch {
      setMessage('Copy was unavailable; select and copy the invitation code manually.')
    }
  }

  return (
    <section className="members-section" id="team" aria-labelledby="members-title">
      <div className="section-heading"><div><div className="card-kicker">WORKSPACE ACCESS</div><h2 id="members-title">Your team</h2></div><p>Owners manage invites and roles. Members and viewers can see the workspace roster.</p></div>
      <div className="members-layout">
        <div className="members-panel">
          <h3>Members ({members.length})</h3>
          <ul className="member-list">{members.map((member) => <li className="member-row" key={member.user_id}>
            <div className="member-person"><strong>{member.display_name}{member.user_id === currentUserId ? ' (you)' : ''}</strong><span>{member.email}</span><small>Joined {formatDate(member.joined_at)}</small></div>
            {isManager && member.role !== 'owner' && (isOwner || member.role !== 'admin') ? <div className="member-actions"><select aria-label={`Role for ${member.display_name}`} value={member.role} disabled={busyId === member.user_id} onChange={(event) => void changeRole(member, event.target.value)}>{isOwner && <option value="admin">Admin</option>}<option value="member">Member</option><option value="viewer">Viewer</option></select><button type="button" className="member-remove" disabled={busyId === member.user_id} onClick={() => void removeMember(member)}>Remove</button></div> : <span className="member-role">{member.role}</span>}
          </li>)}</ul>
        </div>
        <div className="members-panel">
          {invitationToken ? <>
            <h3>Join a workspace</h3>
            <p className="member-empty">We found your invitation link and are joining you automatically. Sign in with the email address the invitation was sent to.</p>
            <form className="member-accept-form" onSubmit={(event) => void acceptInvitation(event)}><label>Invitation link or code<textarea value={acceptToken} onChange={(event) => setAcceptToken(event.target.value)} minLength={32} maxLength={500} rows={3} required /></label><button type="submit" disabled={busyId === 'accept'}>{busyId === 'accept' ? 'Joining…' : 'Try again'}</button></form>
          </> : isManager ? <>
            <h3>Invite someone</h3>
            <p className="member-empty">{invitationEmailConfigured
              ? invitationEmailProvider === 'descope'
                ? 'Descope will email the invitation. If your teammate already has an account, they can sign in with this email and SAHAKARYA will add them automatically.'
                : 'We will email a one-time invitation. Your teammate must sign in with this email address to join.'
              : 'Email delivery is not set up yet. Your teammate can still sign in with the invited email to join automatically, or you can share the one-time link.'}</p>
            <form className="member-invite-form" onSubmit={(event) => void createInvitation(event)}><label>Email<input name="email" type="email" required /></label><label>Role<select name="role" defaultValue="member">{isOwner && <option value="admin">Admin</option>}<option value="member">Member</option><option value="viewer">Viewer</option></select></label><button type="submit" disabled={busyId === 'invite'}>{busyId === 'invite' ? (invitationEmailConfigured ? 'Sending…' : 'Creating…') : invitationEmailConfigured ? 'Send invitation' : 'Create invite link'}</button></form>
            {inviteToken && <div className="invitation-token"><strong>Shareable invitation link</strong><p>{invitationEmailConfigured ? 'Email delivery is enabled. The link is shown once so you can share it directly if needed.' : 'Share this secure link with the invited person; they must sign in with the invited email.'}</p><input aria-label="Invitation link" readOnly value={inviteUrl || inviteToken} onFocus={(event) => event.currentTarget.select()} /><button type="button" onClick={() => void copyToken()}>Copy link</button></div>}
            <h4>Invitations</h4>
            {invitations.length === 0 ? <p className="member-empty">No invitations yet.</p> : <ul className="invitation-list">{invitations.map((invitation) => <li key={invitation.id}><div><strong>{invitation.email}</strong><span>{invitation.role} · {invitation.status}{invitation.status === 'pending' || invitation.status === 'expired' ? ` · expires ${formatDate(invitation.expires_at)}` : ''}</span></div><div className="invitation-actions">{(invitation.status === 'pending' || invitation.status === 'expired') && <button type="button" className="member-remove" disabled={busyId === invitation.id} onClick={() => void resendInvitation(invitation)}>Resend link</button>}{invitation.status === 'pending' && <button type="button" className="member-remove" disabled={busyId === invitation.id} onClick={() => void revokeInvitation(invitation)}>Revoke</button>}</div></li>)}</ul>}
          </> : <>
            <h3>Accept an invitation</h3>
            <p className="member-empty">{acceptToken
              ? 'Invitation link detected. Make sure you are signed in with the invited email, then accept below.'
              : 'Sign in with the invited email, then paste the one-time invitation code or link below.'}</p>
            <form className="member-accept-form" onSubmit={(event) => void acceptInvitation(event)}><label>Invitation code or link<textarea value={acceptToken} onChange={(event) => setAcceptToken(event.target.value)} minLength={32} maxLength={500} rows={3} required /></label><button type="submit" disabled={busyId === 'accept'}>{busyId === 'accept' ? 'Checking…' : 'Accept invitation'}</button></form>
          </>}
        </div>
      </div>
      {message && <p className="members-message" role="status">{message}</p>}
    </section>
  )
}
