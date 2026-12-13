import { useState } from 'react';
import { AlertTriangle, CheckCircle2, KeyRound, Lock, ShieldCheck, UserPlus } from 'lucide-react';
import { apiRequest, setStoredTokens } from '../api';
import type { UserProfile } from '../types';

interface Props {
  onAuthenticated: (user: UserProfile) => void;
}

const DEMO_ACCOUNTS = [
  ['admin', 'Admin!2026', 'Platform Admin'],
  ['investigator', 'Investigator!2026', 'Investigator'],
  ['analyst', 'Analyst!2026', 'Analyst'],
  ['researcher', 'Researcher!2026', 'Researcher'],
  ['viewer', 'Viewer!2026', 'Viewer'],
];

export function AuthGate({ onAuthenticated }: Props) {
  const [mode, setMode] = useState<'login' | 'register' | 'reset'>('login');
  const [identifier, setIdentifier] = useState('investigator');
  const [password, setPassword] = useState('Investigator!2026');
  const [email, setEmail] = useState('');
  const [username, setUsername] = useState('');
  const [fullName, setFullName] = useState('');
  const [verifyToken, setVerifyToken] = useState('');
  const [resetToken, setResetToken] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      const res = await apiRequest('/auth/login', {
        method: 'POST',
        body: JSON.stringify({ identifier, password }),
      });
      setStoredTokens(res.access_token, res.refresh_token);
      onAuthenticated(res.user);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const res = await apiRequest('/auth/register', {
        method: 'POST',
        body: JSON.stringify({ email, username, full_name: fullName, password }),
      });
      if (res.dev_verification_token) {
        setVerifyToken(res.dev_verification_token);
        setNotice(`Account created. Dev verification token prefilled below.`);
      } else {
        setNotice(res.message || 'Account created. Enter verification token sent to your email.');
      }
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleVerifyEmail = async () => {
    if (!verifyToken) return;
    setBusy(true);
    setError('');
    try {
      await apiRequest('/auth/verify-email', {
        method: 'POST',
        body: JSON.stringify({ token: verifyToken }),
      });
      setNotice('Email verified. You may now sign in.');
      setMode('login');
      setIdentifier(username || email);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleForgot = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      const res = await apiRequest('/auth/forgot-password', {
        method: 'POST',
        body: JSON.stringify({ email }),
      });
      if (res.dev_reset_token) {
        setResetToken(res.dev_reset_token);
        setNotice('Reset token issued (prefilled for dev environment).');
      } else {
        setNotice(res.message);
      }
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleResetPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      await apiRequest('/auth/reset-password', {
        method: 'POST',
        body: JSON.stringify({ token: resetToken, new_password: newPassword }),
      });
      setNotice('Password reset successful. Please sign in.');
      setMode('login');
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="authshell">
      <div className="authcard">
        <div className="authbrand">
          <div className="brandmark">T</div>
          <div>
            <b>THADAM</b>
            <small>MEDIA FORENSICS &amp; MISINFORMATION INTELLIGENCE</small>
          </div>
        </div>

        <div className="authtabs" role="tablist">
          <button type="button" className={mode === 'login' ? 'active' : ''} onClick={() => setMode('login')}>
            Sign In
          </button>
          <button type="button" className={mode === 'register' ? 'active' : ''} onClick={() => setMode('register')}>
            Register
          </button>
          <button type="button" className={mode === 'reset' ? 'active' : ''} onClick={() => setMode('reset')}>
            Reset Password
          </button>
        </div>

        {error && (
          <div className="alert error">
            <AlertTriangle size={15} />
            <span>{error}</span>
          </div>
        )}
        {notice && (
          <div className="alert success">
            <CheckCircle2 size={15} />
            <span>{notice}</span>
          </div>
        )}

        {mode === 'login' && (
          <form className="formstack" onSubmit={handleLogin}>
            <div className="field">
              <label htmlFor="login-ident">Username or Email</label>
              <input id="login-ident" value={identifier} onChange={(e) => setIdentifier(e.target.value)} required />
            </div>
            <div className="field">
              <label htmlFor="login-pass">Password</label>
              <input id="login-pass" type="password" value={password} onChange={(e) => setPassword(e.target.value)} required />
            </div>
            <button className="primary full" type="submit" disabled={busy}>
              <Lock size={14} /> {busy ? 'Authenticating…' : 'Sign In to Console'}
            </button>
            <div className="demoroles">
              <small>Local Development Quick-Fill Accounts</small>
              <div className="demochips">
                {DEMO_ACCOUNTS.map(([u, p, label]) => (
                  <button
                    key={u}
                    type="button"
                    onClick={() => {
                      setIdentifier(u);
                      setPassword(p);
                    }}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>
          </form>
        )}

        {mode === 'register' && (
          <div className="formstack">
            <form className="formstack" onSubmit={handleRegister}>
              <div className="field">
                <label htmlFor="reg-name">Full Name</label>
                <input id="reg-name" value={fullName} onChange={(e) => setFullName(e.target.value)} required minLength={2} />
              </div>
              <div className="field">
                <label htmlFor="reg-user">Username</label>
                <input id="reg-user" value={username} onChange={(e) => setUsername(e.target.value)} required minLength={3} />
              </div>
              <div className="field">
                <label htmlFor="reg-email">Email Address</label>
                <input id="reg-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
              </div>
              <div className="field">
                <label htmlFor="reg-pass">Password (8+ characters)</label>
                <input id="reg-pass" type="password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={8} />
              </div>
              <button className="primary full" type="submit" disabled={busy}>
                <UserPlus size={14} /> Create Investigator Account
              </button>
            </form>
            {verifyToken && (
              <div className="formstack" style={{ marginTop: 10, paddingTop: 10, borderTop: '1px solid var(--border)' }}>
                <div className="field">
                  <label htmlFor="verify-tok">Email Verification Token</label>
                  <input id="verify-tok" value={verifyToken} onChange={(e) => setVerifyToken(e.target.value)} />
                </div>
                <button className="outline full" type="button" onClick={handleVerifyEmail} disabled={busy}>
                  <ShieldCheck size={14} /> Verify Email Address
                </button>
              </div>
            )}
          </div>
        )}

        {mode === 'reset' && (
          <div className="formstack">
            <form className="formstack" onSubmit={handleForgot}>
              <div className="field">
                <label htmlFor="forgot-email">Account Email</label>
                <input id="forgot-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
              </div>
              <button className="outline full" type="submit" disabled={busy}>
                <KeyRound size={14} /> Request Password Reset Token
              </button>
            </form>
            <form className="formstack" onSubmit={handleResetPassword} style={{ paddingTop: 10, borderTop: '1px solid var(--border)' }}>
              <div className="field">
                <label htmlFor="reset-tok">Reset Token</label>
                <input id="reset-tok" value={resetToken} onChange={(e) => setResetToken(e.target.value)} required />
              </div>
              <div className="field">
                <label htmlFor="reset-pass">New Password (8+ characters)</label>
                <input id="reset-pass" type="password" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} required minLength={8} />
              </div>
              <button className="primary full" type="submit" disabled={busy}>
                Update Password
              </button>
            </form>
          </div>
        )}
      </div>
    </div>
  );
}
