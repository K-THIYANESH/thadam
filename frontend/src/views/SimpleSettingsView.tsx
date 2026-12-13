import { LogOut, Shield, User as UserIcon } from 'lucide-react';
import { User } from '../types';

interface SimpleSettingsViewProps {
  user: User;
  onLogout: () => void;
}

export function SimpleSettingsView({ user, onLogout }: SimpleSettingsViewProps) {
  const isAdmin = (user.role || '').toLowerCase() === 'admin';

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20, maxWidth: 720, margin: '0 auto' }}>
      <div>
        <h1 style={{ margin: 0, fontSize: '1.5rem', fontWeight: 700 }}>Settings</h1>
        <p style={{ margin: '4px 0 0', color: 'var(--text-muted)' }}>
          Manage your profile, account details, and session.
        </p>
      </div>

      <div className="card">
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 16 }}>
          <UserIcon size={20} style={{ color: 'var(--primary)' }} />
          <h2 style={{ margin: 0, fontSize: '1.1rem' }}>User Profile & Account</h2>
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10, fontSize: '0.95rem' }}>
          <div><strong>Name:</strong> {user.full_name || user.username}</div>
          <div><strong>Username:</strong> {user.username}</div>
          {user.email && <div><strong>Email:</strong> {user.email}</div>}
          <div><strong>Role:</strong> {user.role}</div>
        </div>
      </div>

      <div className="card">
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 12 }}>
          <Shield size={20} style={{ color: 'var(--primary)' }} />
          <h2 style={{ margin: 0, fontSize: '1.1rem' }}>Security</h2>
        </div>
        <p style={{ margin: '0 0 16px', color: 'var(--text-muted)', fontSize: '0.92rem' }}>
          Your session is protected with token-based authentication. Sign out when using a shared device.
        </p>
        <button className="btn btn-secondary" onClick={onLogout}>
          <LogOut size={16} /> Sign Out
        </button>
      </div>

      {isAdmin && (
        <div className="card">
          <h2 style={{ margin: '0 0 8px', fontSize: '1.1rem' }}>Administrator Information</h2>
          <p style={{ margin: 0, color: 'var(--text-muted)', fontSize: '0.92rem' }}>
            You have administrator permissions. System health, model configuration, and user management are documented in{' '}
            <code>docs/user-guide/ADMIN_GUIDE.md</code>.
          </p>
        </div>
      )}
    </div>
  );
}
