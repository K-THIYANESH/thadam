import { useEffect, useState } from 'react';
import { FolderSearch, HelpCircle, Home, PlusCircle, Settings } from 'lucide-react';
import { apiRequest, getStoredTokens, setStoredTokens } from './api';
import { Investigation, User } from './types';
import { SimpleHomeView } from './views/SimpleHomeView';
import { NewInvestigationView } from './views/NewInvestigationView';
import { MyInvestigationsView } from './views/MyInvestigationsView';
import { InvestigationResultsView } from './views/InvestigationResultsView';
import { SimpleSettingsView } from './views/SimpleSettingsView';
import { SimpleHelpView } from './views/SimpleHelpView';

type Tab = 'home' | 'new' | 'investigations' | 'results' | 'settings' | 'help';

export function App() {
  const [user, setUser] = useState<User | null>(null);
  const [authLoading, setAuthLoading] = useState(true);
  const [connectionState, setConnectionState] = useState<'connecting' | 'connected' | 'unavailable' | 'timeout'>('connecting');
  const [authError, setAuthError] = useState<string | null>(null);
  const [retrying, setRetrying] = useState(false);

  const [tab, setTab] = useState<Tab>('home');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [investigations, setInvestigations] = useState<Investigation[]>([]);
  const [loadingList, setLoadingList] = useState(false);

  const loadInvestigations = async () => {
    setLoadingList(true);
    try {
      const list = await apiRequest<Investigation[]>('/investigations?limit=100');
      setInvestigations(Array.isArray(list) ? list : []);
    } catch {
      setInvestigations([]);
    } finally {
      setLoadingList(false);
    }
  };

  const checkHealthAndConnect = async () => {
    setRetrying(true);
    setConnectionState('connecting');
    setAuthError(null);

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 5000);
    try {
      await apiRequest('/health', { signal: controller.signal }, false);
      clearTimeout(timer);
      setConnectionState('connected');
    } catch (err) {
      clearTimeout(timer);
      if (err instanceof DOMException && err.name === 'AbortError') {
        setConnectionState('timeout');
        setAuthError('Connection timed out while reaching the THADAM backend.');
      } else {
        setConnectionState('unavailable');
        setAuthError(err instanceof Error ? err.message : 'Backend is unavailable.');
      }
      setAuthLoading(false);
      setRetrying(false);
      return;
    }

    const { access } = getStoredTokens();
    if (access) {
      try {
        const me = await apiRequest<User>('/auth/me');
        setUser(me);
        await loadInvestigations();
        setAuthLoading(false);
        setRetrying(false);
        return;
      } catch {
        setStoredTokens(null, null);
      }
    }

    try {
      const res = await apiRequest<{ access_token: string; refresh_token: string; user?: User }>('/auth/login', {
        method: 'POST',
        body: JSON.stringify({ identifier: 'admin', password: 'Admin!2026' }),
      });
      setStoredTokens(res.access_token, res.refresh_token);
      const me = res.user || (await apiRequest<User>('/auth/me'));
      setUser(me);
      await loadInvestigations();
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : 'Unable to authenticate with THADAM backend.');
    } finally {
      setAuthLoading(false);
      setRetrying(false);
    }
  };

  useEffect(() => {
    checkHealthAndConnect();
  }, []);

  const handleLogout = () => {
    setStoredTokens(null, null);
    setUser(null);
    setInvestigations([]);
    setSelectedId(null);
    setTab('home');
  };

  const openInvestigation = (id: string) => {
    setSelectedId(id);
    setTab('results');
  };

  if (authLoading) {
    return (
      <div style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', color: 'var(--text-muted)' }}>
        Connecting to THADAM...
      </div>
    );
  }

  if (!user) {
    const title =
      connectionState === 'timeout'
        ? 'Connection timed out'
        : connectionState === 'unavailable'
          ? 'Backend is unavailable'
          : 'Unable to connect to THADAM';
    return (
      <div style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', padding: 20 }}>
        <div className="card" style={{ width: '100%', maxWidth: 420, textAlign: 'center' }}>
          <h1 style={{ margin: '0 0 8px', fontSize: '1.25rem' }}>{title}</h1>
          <p style={{ margin: '0 0 16px', color: 'var(--text-muted)', fontSize: '0.92rem' }}>
            {authError || 'Please make sure the THADAM backend server is running.'}
          </p>
          <button className="btn btn-primary" onClick={checkHealthAndConnect} disabled={retrying}>
            {retrying ? 'Retrying...' : 'Retry'}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <button className="brand" onClick={() => setTab('home')}>
            <span className="brand-badge">T</span>
            <span>THADAM</span>
          </button>

          <nav className="nav-links" aria-label="Main navigation">
            <button className={`nav-btn ${tab === 'home' ? 'active' : ''}`} onClick={() => setTab('home')}>
              <Home size={16} /> Home
            </button>
            <button className={`nav-btn ${tab === 'new' ? 'active' : ''}`} onClick={() => setTab('new')}>
              <PlusCircle size={16} /> New Investigation
            </button>
            <button
              className={`nav-btn ${tab === 'investigations' || tab === 'results' ? 'active' : ''}`}
              onClick={() => setTab('investigations')}
            >
              <FolderSearch size={16} /> My Investigations
            </button>
            <button className={`nav-btn ${tab === 'settings' ? 'active' : ''}`} onClick={() => setTab('settings')}>
              <Settings size={16} /> Settings
            </button>
            <button className={`nav-btn ${tab === 'help' ? 'active' : ''}`} onClick={() => setTab('help')}>
              <HelpCircle size={16} /> Help
            </button>
          </nav>
        </div>
      </header>

      <main className="main-container">
        {tab === 'home' && (
          <SimpleHomeView
            userName={user.full_name || user.username}
            investigations={investigations}
            loading={loadingList}
            onStartNew={() => setTab('new')}
            onOpenInvestigation={openInvestigation}
            onViewAll={() => setTab('investigations')}
          />
        )}

        {tab === 'new' && (
          <NewInvestigationView
            onCreated={async (id) => {
              await loadInvestigations();
              openInvestigation(id);
            }}
          />
        )}

        {tab === 'investigations' && (
          <MyInvestigationsView
            investigations={investigations}
            loading={loadingList}
            onOpenInvestigation={openInvestigation}
            onStartNew={() => setTab('new')}
          />
        )}

        {tab === 'results' && selectedId && (
          <InvestigationResultsView
            investigationId={selectedId}
            onBack={() => {
              loadInvestigations();
              setTab('investigations');
            }}
          />
        )}

        {tab === 'settings' && <SimpleSettingsView user={user} onLogout={handleLogout} />}

        {tab === 'help' && <SimpleHelpView />}
      </main>
    </div>
  );
}

export default App;
