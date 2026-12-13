import { ArrowRight, CheckCircle2, Clock, FileSearch, PlusCircle } from 'lucide-react';
import { Investigation } from '../types';

interface SimpleHomeViewProps {
  userName: string;
  investigations: Investigation[];
  loading: boolean;
  onStartNew: () => void;
  onOpenInvestigation: (id: string) => void;
  onViewAll: () => void;
}

export function statusLabel(status: string): { text: string; tone: 'blue' | 'green' | 'amber' | 'red' | 'gray' } {
  const s = (status || '').toUpperCase();
  if (s === 'QUEUED' || s === 'PENDING' || s === 'WAITING') return { text: 'Waiting to Start', tone: 'gray' };
  if (s === 'RUNNING' || s === 'ANALYZING' || s === 'IN_PROGRESS') return { text: 'Analyzing', tone: 'blue' };
  if (s === 'NEEDS_REVIEW' || s === 'REVIEW_REQUIRED') return { text: 'Review Required', tone: 'amber' };
  if (s === 'COMPLETED' || s === 'DONE') return { text: 'Completed', tone: 'green' };
  if (s === 'FAILED' || s === 'ERROR' || s === 'CANCELLED') return { text: 'Could Not Complete', tone: 'red' };
  return { text: status || 'Waiting to Start', tone: 'gray' };
}

export function SimpleHomeView({
  userName,
  investigations,
  loading,
  onStartNew,
  onOpenInvestigation,
  onViewAll,
}: SimpleHomeViewProps) {
  const total = investigations.length;
  const completed = investigations.filter((i) => ['COMPLETED', 'DONE'].includes((i.status || '').toUpperCase())).length;
  const processing = investigations.filter((i) =>
    ['QUEUED', 'PENDING', 'WAITING', 'RUNNING', 'ANALYZING', 'IN_PROGRESS'].includes((i.status || '').toUpperCase())
  ).length;
  const recent = investigations.slice(0, 5);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
      <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
        <div>
          <h1 style={{ margin: 0, fontSize: '1.65rem', fontWeight: 700 }}>
            Welcome{userName ? `, ${userName}` : ''}
          </h1>
          <p style={{ margin: '8px 0 0', color: 'var(--text-muted)', maxWidth: 680 }}>
            THADAM helps you check whether an image, video, audio clip, website link, or written claim shows signs of
            manipulation or needs closer review. Upload a file or paste a link to get a clear, plain-language report.
          </p>
        </div>
        <div>
          <button className="btn btn-primary btn-lg" onClick={onStartNew}>
            <PlusCircle size={20} />
            Start New Investigation
          </button>
        </div>
      </div>

      <div className="grid-3">
        <div className="card" style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
          <div style={{ padding: 10, borderRadius: 10, background: 'var(--primary-soft)', color: 'var(--primary)' }}>
            <FileSearch size={22} />
          </div>
          <div>
            <div style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>Total Investigations</div>
            <div style={{ fontSize: '1.5rem', fontWeight: 700 }}>{total}</div>
          </div>
        </div>

        <div className="card" style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
          <div style={{ padding: 10, borderRadius: 10, background: 'var(--success-soft)', color: 'var(--success)' }}>
            <CheckCircle2 size={22} />
          </div>
          <div>
            <div style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>Completed</div>
            <div style={{ fontSize: '1.5rem', fontWeight: 700 }}>{completed}</div>
          </div>
        </div>

        <div className="card" style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
          <div style={{ padding: 10, borderRadius: 10, background: 'var(--warning-soft)', color: 'var(--warning)' }}>
            <Clock size={22} />
          </div>
          <div>
            <div style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>Currently Processing</div>
            <div style={{ fontSize: '1.5rem', fontWeight: 700 }}>{processing}</div>
          </div>
        </div>
      </div>

      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
          <h2 style={{ margin: 0, fontSize: '1.15rem', fontWeight: 600 }}>Recent Investigations</h2>
          {total > 0 && (
            <button className="btn btn-secondary" onClick={onViewAll}>
              View All
              <ArrowRight size={16} />
            </button>
          )}
        </div>

        {loading ? (
          <p style={{ color: 'var(--text-muted)', margin: 0 }}>Loading your investigations...</p>
        ) : recent.length === 0 ? (
          <div className="card-muted" style={{ textAlign: 'center', padding: 28 }}>
            <p style={{ margin: '0 0 12px', color: 'var(--text-muted)' }}>
              You have not started any investigations yet.
            </p>
            <button className="btn btn-primary" onClick={onStartNew}>
              Start New Investigation
            </button>
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {recent.map((inv) => {
              const st = statusLabel(inv.status);
              return (
                <div
                  key={inv.id}
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    gap: 12,
                    padding: '12px 14px',
                    border: '1px solid var(--border)',
                    borderRadius: 10,
                    flexWrap: 'wrap',
                  }}
                >
                  <div>
                    <div style={{ fontWeight: 600 }}>
                      {inv.title || inv.submitted_claim || inv.submitted_url || inv.summary || `Investigation ${inv.id.slice(0, 8)}`}
                    </div>
                    <div style={{ fontSize: '0.85rem', color: 'var(--text-subtle)' }}>
                      {inv.created_at ? new Date(inv.created_at).toLocaleDateString() : ''}
                    </div>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <span className={`badge badge-${st.tone}`}>{st.text}</span>
                    <button className="btn btn-secondary" onClick={() => onOpenInvestigation(inv.id)}>
                      View Details
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
