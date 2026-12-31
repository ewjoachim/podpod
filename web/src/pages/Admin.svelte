<script lang="ts">
  import { api, errorMessage, type AdminUser, type Invite, type InviteCreated, type Me } from '../lib/api';
  import PageTitle from '../lib/PageTitle.svelte';
  import { read } from '../lib/playback-log';

  let { me }: { me: Me } = $props();

  let users: AdminUser[] = $state([]);
  let invites: Invite[] = $state([]);
  let error: string | null = $state(null);
  let created: InviteCreated | null = $state(null);
  let copied = $state(false);
  let form = $state({ note: '', grants_admin: false, expires_in_days: 7 });

  async function load(): Promise<void> {
    const [u, i] = await Promise.all([api.GET('/api/admin/users'), api.GET('/api/admin/invites')]);
    users = u.data ?? [];
    invites = i.data ?? [];
    error = u.error || i.error ? errorMessage(u.error ?? i.error) : null;
  }

  $effect(() => {
    load();
  });

  async function createInvite(event: SubmitEvent): Promise<void> {
    event.preventDefault();
    const { data, error: e } = await api.POST('/api/admin/invites', {
      body: { note: form.note || null, grants_admin: form.grants_admin, expires_in_days: form.expires_in_days },
    });
    if (e) return void (error = errorMessage(e));
    created = data;
    copied = false;
    form = { note: '', grants_admin: false, expires_in_days: 7 };
    await load();
  }

  async function copy(url: string): Promise<void> {
    await navigator.clipboard.writeText(url);
    copied = true;
  }

  async function revoke(invite: Invite): Promise<void> {
    if (!confirm(`Revoke this invite${invite.note ? ` (${invite.note})` : ''}?`)) return;
    const { error: e } = await api.POST('/api/admin/invites/{invite_id}/revoke', {
      params: { path: { invite_id: invite.id } },
    });
    if (e) error = errorMessage(e);
    await load();
  }

  async function update(user: AdminUser, patch: { is_admin?: boolean; disabled?: boolean }): Promise<void> {
    const what = patch.disabled === true ? 'Disable' : patch.disabled === false ? 'Re-enable' : patch.is_admin ? 'Make admin:' : 'Remove admin from';
    if (!confirm(`${what} ${user.display_name ?? user.email}?`)) return;
    const { error: e } = await api.PATCH('/api/admin/users/{user_id}', {
      params: { path: { user_id: user.id } },
      body: patch,
    });
    if (e) error = errorMessage(e);
    await load();
  }

  const playbackLog = read().reverse().join('\n');
  const date = (iso: string | null | undefined): string => (iso ? new Date(iso).toLocaleDateString() : '—');
  const who = (u: { display_name: string | null; email: string | null } | null | undefined): string =>
    u ? (u.display_name ?? u.email ?? '?') : '—';
</script>

<main>
  <PageTitle title="Admin" back="/subscriptions" />
  {#if error}<p class="notice error">{error}</p>{/if}

  <section>
    <h2>Invite someone</h2>
    <form class="row" onsubmit={createInvite}>
      <input placeholder="Note" maxlength="200" bind:value={form.note} />
      <label>Valid <input type="number" min="1" max="90" bind:value={form.expires_in_days} /> days</label>
      <label><input type="checkbox" bind:checked={form.grants_admin} /> Admin</label>
      <button class="primary">Create link</button>
    </form>
    {#if created}
      <div class="notice">
        <p>Works once. Copy it now, it won’t be shown again.</p>
        <div class="row">
          <input readonly value={created.url} onfocus={(e) => e.currentTarget.select()} />
          <button onclick={() => copy(created!.url)}>{copied ? 'Copied' : 'Copy'}</button>
        </div>
      </div>
    {/if}
  </section>

  <section>
    <h2>Invites</h2>
    <div class="table-wrap">
      <table>
        <thead><tr><th>Note</th><th>Status</th><th>Created</th><th>Expires</th><th>Used by</th><th></th></tr></thead>
        <tbody>
          {#each invites as invite (invite.id)}
            <tr>
              <td>{invite.note ?? '—'}{#if invite.grants_admin} <span class="tag">admin</span>{/if}</td>
              <td><span class="tag {invite.status}">{invite.status}</span></td>
              <td>{date(invite.created_at)} · {who(invite.created_by)}</td>
              <td>{date(invite.expires_at)}</td>
              <td>{who(invite.used_by)}</td>
              <td>{#if invite.status === 'pending'}<button onclick={() => revoke(invite)}>Revoke</button>{/if}</td>
            </tr>
          {:else}
            <tr><td colspan="6" class="muted">No invites yet.</td></tr>
          {/each}
        </tbody>
      </table>
    </div>
  </section>

  <section>
    <h2>Users</h2>
    <div class="table-wrap">
      <table>
        <thead><tr><th>User</th><th>Sign-in</th><th>Joined</th><th>Last seen</th><th>Sessions</th><th></th></tr></thead>
        <tbody>
          {#each users as user (user.id)}
            <tr class={{ disabled: user.disabled }}>
              <td>
                {user.display_name ?? '—'}<br /><span class="muted">{user.email}</span>
                {#if user.is_admin}<span class="tag">admin</span>{/if}
                {#if user.disabled}<span class="tag revoked">disabled</span>{/if}
              </td>
              <td>{#each user.identities as identity}<div class="muted">{new URL(identity.issuer).host}</div>{/each}</td>
              <td>{date(user.created_at)}{#if user.invited_by}<br /><span class="muted">by {who(user.invited_by)}</span>{/if}</td>
              <td>{date(user.last_seen_at)}</td>
              <td>{user.active_sessions}</td>
              <td class="actions">
                {#if user.id !== me.id}
                  <button onclick={() => update(user, { is_admin: !user.is_admin })}>{user.is_admin ? 'Remove admin' : 'Make admin'}</button>
                  <button onclick={() => update(user, { disabled: !user.disabled })}>{user.disabled ? 'Re-enable' : 'Disable'}</button>
                {:else}
                  <span class="muted">you</span>
                {/if}
              </td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
  </section>

  <section>
    <h2>Playback log</h2>
    <p class="muted small">What happened to the sound on this device, latest first.</p>
    <button onclick={() => navigator.clipboard.writeText(playbackLog)}>Copy</button>
    <pre class="small break">{playbackLog}</pre>
  </section>
</main>
