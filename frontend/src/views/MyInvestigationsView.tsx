import { useMemo, useState } from 'react';
import { Search } from 'lucide-react';
import { Investigation } from '../types';
import { statusLabel } from './SimpleHomeView';

interface MyInvestigationsViewProps {
  investigations: Investigation[];
  loading: boolean;
  onOpenInvestigation: (id: string) => void;
  onStartNew: () => void;
}

export function MyInvestigationsView({
  investigations,
  loading,
  onOpenInvestigation,
  onStartNew,
}: MyInvestigationsViewProps) {
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('ALL');

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return investigations.filter((inv) => {
      const st = statusLabel(inv.status).text;
      if (statusFilter !== 'ALL' && st !== statusFilter) return false;
      if (!q) return true;
      return (
        (inv.title || '').toLowerCase().includes(q) ||
        (inv.description || '').toLowerCase().includes(q) ||
        (inv.summary || '').toLowerCase().includes(q)
      );
    });
  }, [investigations, query, statusFilter]);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <div>
          <h1 style={{ margin: 0, fontSize: '1.5rem', fontWeight: 700 }}>My Investigations</h1>
          <p style={{ margin: '4px 0 0', color: 'var(--text-muted)' }}>
            View all content checks you have started and open their results.
          </p>
        </div>
        <button className="btn btn-primary" onClick={onStartNew}>
          Start New Investigation
        </button>
      </div>

      <div className="card" style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center' }}>
        <div style={{ position: 'relative', flex: '1 1 260px' }}>
          <Search
            size={18}
            style={{ position: 'absolute', left: 12, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-subtle)' }}
          />
          <input
            className="input"
            style={{ paddingLeft: 38 }}
            placeholder="Search by title or description..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
        <select
          className="select"
          style={{ width: 'auto', minWidth: 200 }}
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
        >
          <option value="ALL">All Statuses</option>
          <option value="Waiting to Start">Waiting to Start</option>
          <option value="Analyzing">Analyzing</option>
          <option value="Review Required">Review Required</option>
          <option value="Completed">Completed</option>
          <option value="Could Not Complete">Could Not Complete</option>
        </select>
      </div>

      {loading ? (
        <div className="card">Loading investigations...</div>
      ) : filtered.length === 0 ? (
        <div className="card" style={{ textAlign: 'center', padding: 36 }}>
          <p style={{ margin: '0 0 12px', color: 'var(--text-muted)' }}>
            No investigations match your search or filter.
          </p>
          <button className="btn btn-secondary" onClick={() => { setQuery(''); setStatusFilter('ALL'); }}>
            Clear Filters
          </button>
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {filtered.map((inv) => {
            const st = statusLabel(inv.status);
            const contentType = inv.media_id
              ? 'Uploaded Media'
              : inv.submitted_url
                ? 'Website / Social Link'
                : inv.submitted_claim
                  ? 'Text / Claim'
                  : 'Investigation';
            const displayTitle =
              inv.title || inv.submitted_claim || inv.submitted_url || inv.summary || `Investigation ${inv.id.slice(0, 8)}`;
            return (
              <div
                key={inv.id}
                className="card"
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  gap: 16,
                  flexWrap: 'wrap',
                  padding: 18,
                }}
              >
                <div style={{ flex: '1 1 320px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                    <span style={{ fontWeight: 600, fontSize: '1.05rem' }}>{displayTitle}</span>
                    <span className={`badge badge-${st.tone}`}>{st.text}</span>
                  </div>
                  <div style={{ fontSize: '0.85rem', color: 'var(--text-subtle)', marginTop: 4 }}>
                    {contentType} • {inv.created_at ? new Date(inv.created_at).toLocaleString() : 'Recently'}
                  </div>
                  {(inv.summary || inv.description) && (
                    <p style={{ margin: '8px 0 0', fontSize: '0.92rem', color: 'var(--text-muted)' }}>
                      {inv.summary || inv.description}
                    </p>
                  )}
                </div>
                <button className="btn btn-secondary" onClick={() => onOpenInvestigation(inv.id)}>
                  View Details
                </button>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
