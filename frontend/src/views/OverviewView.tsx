import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  AudioLines,
  Bell,
  ChevronRight,
  Cpu,
  Database,
  FileSearch,
  GitBranch,
  Server,
  ShieldCheck,
  Video,
} from 'lucide-react';
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { fmtDate } from '../api';
import type { AnyRecord, NavPage, UserProfile } from '../types';

interface Props {
  user: UserProfile;
  dash: AnyRecord;
  cases: AnyRecord[];
  feed: AnyRecord[];
  models: AnyRecord;
  notifications: AnyRecord[];
  onNavigate: (page: NavPage) => void;
  onOpenCase: (id: string) => void;
  onMarkAllRead: () => void;
}

function verdictTone(v?: string) {
  if (v === 'CONTRADICTED' || v === 'MISLEADING' || v === 'FAILED') return 'red';
  if (v === 'SUPPORTED' || v === 'COMPLETED') return 'green';
  return 'amber';
}

const PRIORITY_COLORS: Record<string, string> = {
  LOW: '#64748b',
  MEDIUM: '#38bdf8',
  HIGH: '#f59e0b',
  CRITICAL: '#ef4444',
};

export function OverviewView({
  user,
  dash,
  cases,
  feed,
  models,
  notifications,
  onNavigate,
  onOpenCase,
  onMarkAllRead,
}: Props) {
  const deps = models.dependencies || {};
  const unread = notifications.filter((n) => !n.is_read);
  const sysHealth = dash.system_health || {};

  const priorityData = Object.entries(dash.priority_distribution || { LOW: 0, MEDIUM: 0, HIGH: 0, CRITICAL: 0 }).map(
    ([name, count]) => ({ name, count })
  );
  const agentExecData = Object.entries(dash.agent_execution_summary || {}).map(([status, count]) => ({
    status,
    count,
  }));

  return (
    <>
      <div className="pagehead">
        <div>
          <div className="eyebrow">EXECUTIVE COMMAND / 01</div>
          <h1>Welcome, {user.full_name}.</h1>
          <p>
            Role: <span className="mono">{user.role}</span> · Monitor media authenticity, verify claims, inspect
            provenance, and trace propagation.
          </p>
        </div>
        <div className="headactions">
          <button className="outline" onClick={() => onNavigate('Media Analysis')}>
            Upload Media / URL
          </button>
          <button className="primary" onClick={() => onNavigate('Investigations')}>
            <FileSearch size={15} /> Open Case Workspace
          </button>
        </div>
      </div>

      <div className="metricgrid">
        <div className="metric card">
          <div className="metrichead">
            <span>Total Investigations</span>
            <FileSearch className="metricicon blue" size={18} />
          </div>
          <strong>{dash.total_investigations ?? cases.length ?? '—'}</strong>
          <small>{dash.evidence_records ?? 0} SHA-256 evidence records</small>
        </div>
        <div className="metric card">
          <div className="metrichead">
            <span>Active Investigations</span>
            <Activity className="metricicon purple" size={18} />
          </div>
          <strong>{dash.active_investigations ?? '—'}</strong>
          <small>Draft, queued, processing, or under review</small>
        </div>
        <div className="metric card">
          <div className="metrichead">
            <span>Completed Investigations</span>
            <ShieldCheck className="metricicon green" size={18} />
          </div>
          <strong>{dash.completed_investigations ?? '—'}</strong>
          <small>Persisted with versioned signed reports</small>
        </div>
        <div className="metric card">
          <div className="metrichead">
            <span>Failed Investigations</span>
            <AlertTriangle className="metricicon orange" size={18} />
          </div>
          <strong>{dash.failed_investigations ?? 0}</strong>
          <small>{dash.posts_monitored ?? 0} SimuSocial posts monitored</small>
        </div>
      </div>

      <div className="grid two">
        <section className="card cardpad">
          <div className="sectionhead" style={{ padding: '0 0 10px' }}>
            <div>
              <h2>Investigation Priority Distribution</h2>
              <p>Live distribution across accessible investigations</p>
            </div>
          </div>
          <div style={{ height: 200 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={priorityData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e2d4a" vertical={false} />
                <XAxis dataKey="name" tick={{ fill: '#9aa9c1', fontSize: 11 }} />
                <YAxis tick={{ fill: '#9aa9c1', fontSize: 11 }} allowDecimals={false} />
                <Tooltip contentStyle={{ background: '#0d1526', border: '1px solid #1e2d4a' }} />
                <Bar dataKey="count" radius={[4, 4, 0, 0]}>
                  {priorityData.map((entry) => (
                    <Cell key={entry.name} fill={PRIORITY_COLORS[entry.name] || '#38bdf8'} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="card cardpad">
          <div className="sectionhead" style={{ padding: '0 0 10px' }}>
            <div>
              <h2>Agent Execution Status</h2>
              <p>Persisted specialist execution outcomes across cases</p>
            </div>
          </div>
          <div style={{ height: 200 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={agentExecData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e2d4a" vertical={false} />
                <XAxis dataKey="status" tick={{ fill: '#9aa9c1', fontSize: 10 }} />
                <YAxis tick={{ fill: '#9aa9c1', fontSize: 11 }} allowDecimals={false} />
                <Tooltip contentStyle={{ background: '#0d1526', border: '1px solid #1e2d4a' }} />
                <Bar dataKey="count" fill="#38bdf8" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>
      </div>

      <div className="grid two">
        <section className="card">
          <div className="sectionhead">
            <div>
              <h2>Recent Investigations</h2>
              <p>Persisted multi-agent investigations accessible to your account.</p>
            </div>
            <button className="textbtn" onClick={() => onNavigate('Investigations')}>
              View all <ArrowUpRight size={14} />
            </button>
          </div>
          {cases.length ? (
            cases.slice(0, 6).map((c) => (
              <div className="caseitem" key={c.id} onClick={() => onOpenCase(c.id)}>
                <div className="caseicon">
                  <FileSearch size={16} />
                </div>
                <div className="casebody">
                  <b>{c.title || c.id}</b>
                  <small>{c.summary || c.submitted_claim || c.post_id || 'Investigation record'}</small>
                </div>
                <span className={`tag ${verdictTone(c.claim_verdict)}`}>{c.claim_verdict || c.status}</span>
                <ChevronRight size={15} />
              </div>
            ))
          ) : (
            <div className="empty">
              <FileSearch size={24} />
              <p>No investigations yet. Create one in Investigations or SimuSocial.</p>
            </div>
          )}
        </section>

        <section className="card">
          <div className="sectionhead">
            <div>
              <h2>System Health &amp; Forensic Readiness</h2>
              <p>Live backend services, worker mode, and model adapter status.</p>
            </div>
            <button className="textbtn" onClick={() => onNavigate('Settings')}>
              Diagnostics <ArrowUpRight size={14} />
            </button>
          </div>
          <div className="capability">
            <span className="capicon">
              <Server size={16} />
            </span>
            <div>
              <b>Core Backend &amp; Storage</b>
              <small>
                DB={sysHealth.database || 'connected'} · Storage={sysHealth.storage_backend || 'local'} · Worker=
                {sysHealth.worker_mode || 'inprocess'}
              </small>
            </div>
            <span className="tag green">HEALTHY</span>
          </div>
          <div className="capability">
            <span className="capicon">
              <FileSearch size={16} />
            </span>
            <div>
              <b>Claim Verification &amp; FTS5 Retrieval</b>
              <small>Atomic claim decomposition, entity extraction &amp; evidence ranking</small>
            </div>
            <span className="tag green">READY</span>
          </div>
          <div className="capability">
            <span className="capicon">
              <GitBranch size={16} />
            </span>
            <div>
              <b>NetworkX Propagation Intelligence</b>
              <small>Community detection, PageRank/betweenness &amp; cascade depth</small>
            </div>
            <span className="tag green">READY</span>
          </div>
          <div className="capability">
            <span className="capicon">
              <Video size={16} />
            </span>
            <div>
              <b>Visual Forensics &amp; Deepfake Adapter</b>
              <small>
                EXIF/bytes active · ffmpeg={deps.ffmpeg ? 'yes' : 'no'} · deepfake weights=
                {(models.catalog || []).find((m: AnyRecord) => m.id === 'visual-deepfake-classifier')?.status ||
                  'MODEL_UNAVAILABLE'}
              </small>
            </div>
            <span className="tag amber">
              {(models.catalog || []).find((m: AnyRecord) => m.id === 'visual-deepfake-classifier')?.status ===
              'AVAILABLE'
                ? 'MODEL READY'
                : 'SIGNALS ONLY'}
            </span>
          </div>
          <div className="capability">
            <span className="capicon">
              <AudioLines size={16} />
            </span>
            <div>
              <b>Audio Intelligence &amp; Spoof Adapter</b>
              <small>
                WAV VAD/spectrogram/fingerprint active · Whisper={deps.whisper ? 'installed' : 'unconfigured'}
              </small>
            </div>
            <span className="tag amber">SIGNALS ONLY</span>
          </div>
          <div className="footnote">
            Deterministic forensic checks are never presented as trained AI predictions. Unconfigured ML classifiers
            report <span className="mono">MODEL_UNAVAILABLE</span>.
          </div>
        </section>
      </div>

      <div className="grid two">
        <section className="card">
          <div className="sectionhead">
            <div>
              <h2>Processing Activity</h2>
              <p>Latest specialist agent runs across investigations</p>
            </div>
            <Cpu size={16} className="muted" />
          </div>
          {(dash.processing_activity || []).length ? (
            dash.processing_activity.slice(0, 6).map((act: AnyRecord) => (
              <div className="caseitem" key={act.id} onClick={() => onOpenCase(act.investigation_id)}>
                <div className="caseicon">
                  <Activity size={15} />
                </div>
                <div className="casebody">
                  <b>
                    {act.agent_name} · <span className="mono">{act.investigation_id}</span>
                  </b>
                  <small>
                    {act.execution_time_ms}ms · attempts: {act.attempt_count || 1} · {fmtDate(act.created_at)}
                  </small>
                </div>
                <span className={`tag ${verdictTone(act.status)}`}>{act.status}</span>
              </div>
            ))
          ) : (
            <div className="empty">
              <Activity size={22} />
              <p>No agent processing runs yet.</p>
            </div>
          )}
        </section>

        <section className="card">
          <div className="sectionhead">
            <div>
              <h2>Recent Evidence</h2>
              <p>Latest SHA-256 hashed evidence records in vault</p>
            </div>
            <button className="textbtn" onClick={() => onNavigate('Evidence Vault')}>
              Explore vault <ArrowUpRight size={14} />
            </button>
          </div>
          {(dash.recent_evidence || []).length ? (
            dash.recent_evidence.slice(0, 6).map((ev: AnyRecord) => (
              <div className="caseitem" key={ev.id} onClick={() => onNavigate('Evidence Vault')}>
                <div className="caseicon">
                  <Database size={15} />
                </div>
                <div className="casebody">
                  <b>
                    {ev.evidence_type} · <span className="muted">{ev.agent_name}</span>
                  </b>
                  <small className="mono">
                    {ev.source_id} · {ev.evidence_hash?.slice(0, 14)}…
                  </small>
                </div>
                <span className="tag">{fmtDate(ev.created_at)}</span>
              </div>
            ))
          ) : (
            <div className="empty">
              <Database size={22} />
              <p>No recent evidence records.</p>
            </div>
          )}
        </section>
      </div>

      <div className="grid two">
        <section className="card">
          <div className="sectionhead">
            <div>
              <h2>Notifications &amp; Audit Alerts</h2>
              <p>{unread.length} unread system/investigation alerts</p>
            </div>
            {unread.length > 0 && (
              <button className="outline" onClick={onMarkAllRead}>
                Mark all read
              </button>
            )}
          </div>
          {notifications.length ? (
            notifications.slice(0, 5).map((n) => (
              <div className="caseitem" key={n.id} onClick={() => n.investigation_id && onOpenCase(n.investigation_id)}>
                <div className="caseicon">
                  <Bell size={15} />
                </div>
                <div className="casebody">
                  <b>{n.title}</b>
                  <small>{n.message}</small>
                </div>
                <span className={`tag ${n.is_read ? '' : 'amber'}`}>{n.is_read ? 'READ' : 'NEW'}</span>
              </div>
            ))
          ) : (
            <div className="empty">
              <Bell size={22} />
              <p>No notifications yet.</p>
            </div>
          )}
        </section>

        <section className="card">
          <div className="sectionhead">
            <div>
              <h2>SimuSocial Research Feed Preview</h2>
              <p>Labeled synthetic scenario posts available for testing</p>
            </div>
            <button className="outline" onClick={() => onNavigate('SimuSocial')}>
              Open SimuSocial
            </button>
          </div>
          {feed.slice(0, 4).map((p) => (
            <div className="caseitem" key={p.id} onClick={() => onNavigate('SimuSocial')}>
              <div className="avatar small">{(p.handle || 'OB').slice(0, 2).toUpperCase()}</div>
              <div className="casebody">
                <b>@{p.handle}</b>
                <small>{p.caption}</small>
              </div>
              <span className="tag purple">SYNTHETIC · {p.scenario_id}</span>
            </div>
          ))}
        </section>
      </div>
    </>
  );
}
