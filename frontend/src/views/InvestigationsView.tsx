import { useEffect, useMemo, useState } from 'react';
import {
  Activity,
  Archive,
  CheckCircle2,
  Download,
  FileSearch,
  Pause,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Send,
  ShieldAlert,
  X,
} from 'lucide-react';
import { API_ROOT, apiDownload, apiRequest, authenticatedMediaUrl, fmtDate, getStoredTokens } from '../api';
import type { AnyRecord, UserProfile } from '../types';

interface Props {
  user: UserProfile;
  cases: AnyRecord[];
  mediaList: AnyRecord[];
  feed: AnyRecord[];
  userDirectory: AnyRecord[];
  teams: AnyRecord[];
  detail: AnyRecord | null;
  setDetail: (d: AnyRecord | null) => void;
  onAction: (fn: () => Promise<any>, message?: string) => Promise<any>;
  onOpenCase: (id: string) => Promise<void>;
}

const ALL_AGENTS = [
  'Visual Forensics',
  'Audio Intelligence',
  'Claim Verification',
  'Social Propagation',
  'Media Provenance',
];

function statusTone(s?: string) {
  if (s === 'COMPLETED' || s === 'SUPPORTED' || s === 'CONFIRMED') return 'green';
  if (s === 'FAILED' || s === 'CANCELLED' || s === 'CONTRADICTED' || s === 'REJECTED') return 'red';
  if (s === 'PROCESSING' || s === 'QUEUED' || s === 'RUNNING') return 'purple';
  return 'amber';
}

export function InvestigationsView({
  user,
  cases,
  mediaList,
  feed,
  userDirectory,
  teams,
  detail,
  setDetail,
  onAction,
  onOpenCase,
}: Props) {
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [priorityFilter, setPriorityFilter] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [showCreate, setShowCreate] = useState(false);

  // Create form state
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [category, setCategory] = useState('media_authenticity');
  const [priority, setPriority] = useState('MEDIUM');
  const [assigneeId, setAssigneeId] = useState('');
  const [submittedClaim, setSubmittedClaim] = useState('');
  const [submittedUrl, setSubmittedUrl] = useState('');
  const [selectedPostId, setSelectedPostId] = useState('');
  const [selectedMediaId, setSelectedMediaId] = useState('');
  const [startImmediately, setStartImmediately] = useState(true);
  const [asyncMode, setAsyncMode] = useState(true);

  // Detail sub-forms
  const [noteText, setNoteText] = useState('');
  const [attachMediaId, setAttachMediaId] = useState('');
  const [shareTeamId, setShareTeamId] = useState('');
  const [sharePerm, setSharePerm] = useState<'read' | 'edit'>('read');
  const [linkSrcEv, setLinkSrcEv] = useState('');
  const [linkTgtEv, setLinkTgtEv] = useState('');
  const [linkRelType, setLinkRelType] = useState<'corroborates' | 'contradicts' | 'derived_from' | 'references'>('corroborates');
  const [evSource, setEvSource] = useState('source:official-bulletin');
  const [evObs, setEvObs] = useState('');
  const [evRel, setEvRel] = useState('Official source document; analyst verification logged.');
  const [evStance, setEvStance] = useState<'supports' | 'contradicts' | 'neutral'>('contradicts');
  const [revTarget, setRevTarget] = useState('overall');
  const [revDisp, setRevDisp] = useState<'CONFIRMED' | 'REJECTED' | 'INCONCLUSIVE'>('CONFIRMED');
  const [revRationale, setRevRationale] = useState('');
  const [overrideClaimId, setOverrideClaimId] = useState('');
  const [overrideVerdict, setOverrideVerdict] = useState('SUPPORTED');
  const [overrideReason, setOverrideReason] = useState('');
  const [rerunAgents, setRerunAgents] = useState<string[]>([...ALL_AGENTS]);

  // SSE live progress listener when detail is QUEUED or PROCESSING
  useEffect(() => {
    if (!detail || !['QUEUED', 'PROCESSING'].includes(detail.status)) return;
    const { access } = getStoredTokens();
    const url = `${API_ROOT}/api/v1/investigations/${detail.id}/stream${access ? `?access_token=${encodeURIComponent(access)}` : ''}`;
    const es = new EventSource(url);
    es.onmessage = async (evt) => {
      try {
        const msg = JSON.parse(evt.data);
        setDetail((prev: AnyRecord | null) => {
          if (!prev || prev.id !== msg.id) return prev;
          const nextAgents = Array.isArray(msg.agents) && msg.agents.length
            ? msg.agents.map((sa: AnyRecord) => {
                const existing = (prev.agents || []).find((pa: AnyRecord) => pa.agent_name === sa.agent_name);
                return existing ? { ...existing, ...sa } : { id: sa.agent_name, findings: {}, ...sa };
              })
            : prev.agents;
          return {
            ...prev,
            status: msg.status,
            progress_pct: msg.progress_pct,
            current_stage: msg.current_stage,
            agents: nextAgents,
          };
        });
        if (['COMPLETED', 'FAILED', 'CANCELLED', 'UNDER_REVIEW', 'NEEDS_MORE_EVIDENCE'].includes(msg.status)) {
          es.close();
          const fresh = await apiRequest(`/investigations/${detail.id}`);
          setDetail(fresh);
        }
      } catch {
        // ignore parse error
      }
    };
    es.onerror = () => es.close();
    return () => es.close();
  }, [detail?.id, detail?.status]);

  const canWrite = user.permissions.includes('investigations:write');
  const canCreate = user.permissions.includes('investigations:create');
  const canReview = user.permissions.includes('investigations:review');

  const filtered = useMemo(() => {
    const q = search.toLowerCase();
    return cases.filter((c) => {
      if (statusFilter && c.status !== statusFilter) return false;
      if (priorityFilter && c.priority !== priorityFilter) return false;
      if (categoryFilter && c.category !== categoryFilter) return false;
      if (!q) return true;
      return `${c.id} ${c.title} ${c.summary} ${c.submitted_claim || ''} ${c.claim_verdict}`.toLowerCase().includes(q);
    });
  }, [cases, search, statusFilter, priorityFilter, categoryFilter]);

  const handleInlineUpload = async (file: File) => {
    await onAction(async () => {
      const form = new FormData();
      form.append('file', file);
      const { access } = getStoredTokens();
      const resp = await fetch(`${API_ROOT}/api/v1/media/upload`, {
        method: 'POST',
        credentials: 'include',
        headers: access ? { Authorization: `Bearer ${access}` } : {},
        body: form,
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || 'Upload failed');
      setSelectedMediaId(data.media_asset_id);
      return data;
    }, `Uploaded ${file.name} and selected for investigation.`);
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    await onAction(async () => {
      const created = await apiRequest('/investigations', {
        method: 'POST',
        body: JSON.stringify({
          title: title || undefined,
          description,
          category,
          priority,
          assignee_id: assigneeId || undefined,
          submitted_claim: submittedClaim || undefined,
          submitted_url: submittedUrl || undefined,
          post_id: selectedPostId || undefined,
          media_asset_id: selectedMediaId || undefined,
          start_immediately: startImmediately,
          async_mode: asyncMode,
        }),
      });
      setShowCreate(false);
      setTitle('');
      setDescription('');
      setSubmittedClaim('');
      setSubmittedUrl('');
      setAssigneeId('');
      setDetail(created);
    }, 'Investigation created.');
  };

  if (detail) {
    return (
      <>
        <button className="backbtn" onClick={() => setDetail(null)}>
          ← Back to all investigations
        </button>

        <div className="card cardpad" style={{ marginBottom: 16 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: 16, flexWrap: 'wrap' }}>
            <div style={{ flex: 1, minWidth: 260 }}>
              <div className="eyebrow">
                CASE {detail.id} · {detail.category} · PRIORITY {detail.priority}
              </div>
              <h2 style={{ margin: '0 0 6px', fontFamily: 'Space Grotesk' }}>{detail.title}</h2>
              <p className="muted" style={{ margin: 0 }}>
                {detail.submitted_claim || detail.post?.caption || detail.description || 'No textual claim attached.'}
              </p>
              {detail.submitted_url && (
                <div style={{ marginTop: 6 }}>
                  <span className="muted">Submitted URL: </span>
                  <code>{detail.submitted_url}</code>
                </div>
              )}
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 8 }}>
              <span className={`tag ${statusTone(detail.status)}`}>{detail.status}</span>
              <span className="muted">
                Stage: {detail.current_stage} ({detail.progress_pct ?? 0}%)
              </span>
            </div>
          </div>

          <div className="progressbar" aria-label="Investigation progress">
            <div style={{ width: `${detail.progress_pct ?? 0}%` }} />
          </div>

          {canWrite && (
            <div className="grid three" style={{ marginTop: 14, marginBottom: 0 }}>
              <div className="field">
                <label>Assigned Investigator</label>
                <select
                  value={detail.assignee?.id || ''}
                  onChange={(e) =>
                    onAction(async () => {
                      setDetail(
                        await apiRequest(`/investigations/${detail.id}`, {
                          method: 'PATCH',
                          body: JSON.stringify({ assignee_id: e.target.value || '' }),
                        })
                      );
                    }, 'Investigator assignment updated.')
                  }
                >
                  <option value="">Unassigned</option>
                  {userDirectory.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.full_name} (@{u.username} · {u.role})
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Attach Additional Media</label>
                <div className="pillrow" style={{ flexWrap: 'nowrap' }}>
                  <select value={attachMediaId} onChange={(e) => setAttachMediaId(e.target.value)}>
                    <option value="">Select media asset…</option>
                    {mediaList.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.filename} ({m.media_kind})
                      </option>
                    ))}
                  </select>
                  <button
                    className="outline"
                    type="button"
                    disabled={!attachMediaId}
                    onClick={() =>
                      onAction(async () => {
                        setDetail(
                          await apiRequest(`/investigations/${detail.id}/media`, {
                            method: 'POST',
                            body: JSON.stringify({ media_asset_id: attachMediaId }),
                          })
                        );
                        setAttachMediaId('');
                      }, 'Media asset attached to investigation.')
                    }
                  >
                    Attach
                  </button>
                </div>
              </div>
              <div className="field">
                <label>Share With Team</label>
                <div className="pillrow" style={{ flexWrap: 'nowrap' }}>
                  <select value={shareTeamId} onChange={(e) => setShareTeamId(e.target.value)}>
                    <option value="">Select team…</option>
                    {teams.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.name}
                      </option>
                    ))}
                  </select>
                  <select style={{ width: 80 }} value={sharePerm} onChange={(e) => setSharePerm(e.target.value as any)}>
                    <option value="read">read</option>
                    <option value="edit">edit</option>
                  </select>
                  <button
                    className="outline"
                    type="button"
                    disabled={!shareTeamId}
                    onClick={() =>
                      onAction(async () => {
                        setDetail(
                          await apiRequest(`/investigations/${detail.id}/share`, {
                            method: 'POST',
                            body: JSON.stringify({ team_id: shareTeamId, permission: sharePerm }),
                          })
                        );
                        setShareTeamId('');
                      }, 'Investigation shared with team.')
                    }
                  >
                    Share
                  </button>
                </div>
              </div>
            </div>
          )}

          {canWrite && (
            <div className="pillrow" style={{ marginTop: 14 }}>
              {detail.status === 'DRAFT' && (
                <button
                  className="outline"
                  onClick={() =>
                    onAction(async () => {
                      setDetail(
                        await apiRequest(`/investigations/${detail.id}/transition`, {
                          method: 'POST',
                          body: JSON.stringify({ action: 'submit' }),
                        })
                      );
                    }, 'Investigation submitted.')
                  }
                >
                  <Send size={13} /> Submit
                </button>
              )}
              {['DRAFT', 'SUBMITTED', 'FAILED', 'CANCELLED'].includes(detail.status) && (
                <button
                  className="primary"
                  onClick={() =>
                    onAction(async () => {
                      setDetail(
                        await apiRequest(`/investigations/${detail.id}/transition`, {
                          method: 'POST',
                          body: JSON.stringify({ action: detail.status === 'FAILED' ? 'retry' : 'start' }),
                        })
                      );
                    }, 'Investigation queued for processing.')
                  }
                >
                  <Play size={13} /> {detail.status === 'FAILED' ? 'Retry Processing' : 'Start Processing'}
                </button>
              )}
              {['QUEUED', 'PROCESSING'].includes(detail.status) && (
                <>
                  <button
                    className="outline"
                    onClick={() =>
                      onAction(async () => {
                        setDetail(
                          await apiRequest(`/investigations/${detail.id}/transition`, {
                            method: 'POST',
                            body: JSON.stringify({ action: detail.paused ? 'resume' : 'pause' }),
                          })
                        );
                      })
                    }
                  >
                    <Pause size={13} /> {detail.paused ? 'Resume' : 'Pause'}
                  </button>
                  <button
                    className="danger"
                    onClick={() =>
                      onAction(async () => {
                        setDetail(
                          await apiRequest(`/investigations/${detail.id}/transition`, {
                            method: 'POST',
                            body: JSON.stringify({ action: 'cancel' }),
                          })
                        );
                      }, 'Cancellation requested.')
                    }
                  >
                    Cancel
                  </button>
                </>
              )}
              {detail.status !== 'COMPLETED' && detail.status !== 'ARCHIVED' && (
                <button
                  className="outline"
                  onClick={() =>
                    onAction(async () => {
                      setDetail(
                        await apiRequest(`/investigations/${detail.id}/transition`, {
                          method: 'POST',
                          body: JSON.stringify({ action: 'complete' }),
                        })
                      );
                    }, 'Marked completed.')
                  }
                >
                  <CheckCircle2 size={13} /> Mark Complete
                </button>
              )}
              {detail.status !== 'NEEDS_MORE_EVIDENCE' && detail.status !== 'ARCHIVED' && (
                <button
                  className="outline"
                  onClick={() =>
                    onAction(async () => {
                      setDetail(
                        await apiRequest(`/investigations/${detail.id}/transition`, {
                          method: 'POST',
                          body: JSON.stringify({ action: 'needs_evidence' }),
                        })
                      );
                    })
                  }
                >
                  <ShieldAlert size={13} /> Needs More Evidence
                </button>
              )}
              {detail.status !== 'ARCHIVED' ? (
                <button
                  className="outline"
                  onClick={() =>
                    onAction(async () => {
                      setDetail(
                        await apiRequest(`/investigations/${detail.id}/transition`, {
                          method: 'POST',
                          body: JSON.stringify({ action: 'archive' }),
                        })
                      );
                    }, 'Investigation archived.')
                  }
                >
                  <Archive size={13} /> Archive
                </button>
              ) : (
                <button
                  className="outline"
                  onClick={() =>
                    onAction(async () => {
                      setDetail(
                        await apiRequest(`/investigations/${detail.id}/transition`, {
                          method: 'POST',
                          body: JSON.stringify({ action: 'reopen' }),
                        })
                      );
                    }, 'Investigation reopened.')
                  }
                >
                  <RotateCcw size={13} /> Reopen
                </button>
              )}
            </div>
          )}
        </div>

        <div className="metricgrid">
          <div className="metric card">
            <span>Media Authenticity</span>
            <strong style={{ fontSize: 15 }}>{detail.media_assessment}</strong>
            <small>Visual / Audio ML adapter state</small>
          </div>
          <div className="metric card">
            <span>Claim Verdict</span>
            <strong style={{ fontSize: 15 }}>{detail.claim_verdict}</strong>
            <small>Independent factual claim assessment</small>
          </div>
          <div className="metric card">
            <span>Provenance Status</span>
            <strong style={{ fontSize: 15 }}>{detail.provenance_assessment}</strong>
            <small>C2PA / XMP / Hash identity</small>
          </div>
          <div className="metric card">
            <span>Propagation Indicators</span>
            <strong style={{ fontSize: 15 }}>{detail.propagation_assessment}</strong>
            <small>Recommendation: {detail.recommendation}</small>
          </div>
        </div>

        {detail.media_assets?.length > 0 && (
          <section className="card cardpad mediaPreview" style={{ marginBottom: 16 }}>
            <h2 style={{ margin: '0 0 10px' }}>Attached Media Assets ({detail.media_assets.length})</h2>
            <div className="grid two">
              {detail.media_assets.map((m: AnyRecord) => (
                <div key={m.id} style={{ border: '1px solid var(--border)', borderRadius: 10, padding: 12 }}>
                  <div style={{ marginBottom: 8 }}>
                    <b>{m.filename}</b>
                    <div className="muted mono">
                      {m.mime_type} · SHA-256: {m.sha256}
                    </div>
                  </div>
                  {m.mime_type.startsWith('image/') && (
                    <img src={authenticatedMediaUrl(m.url)} alt={m.filename} />
                  )}
                  {m.mime_type.startsWith('video/') && (
                    <video controls src={authenticatedMediaUrl(m.url)} />
                  )}
                  {m.mime_type.startsWith('audio/') && (
                    <audio controls src={authenticatedMediaUrl(m.url)} style={{ width: '100%' }} />
                  )}
                </div>
              ))}
            </div>
          </section>
        )}

        {detail.conflicting_findings?.length > 0 && (
          <section className="card cardpad" style={{ marginBottom: 16, borderColor: 'rgba(245, 158, 11, 0.45)' }}>
            <h2 style={{ margin: '0 0 8px', color: '#fcd34d' }}>
              Preserved Conflicting Findings ({detail.conflicting_findings.length})
            </h2>
            <p className="muted" style={{ margin: '0 0 10px' }}>
              THADAM preserves cross-agent and evidence disagreements rather than averaging or hiding them.
            </p>
            {detail.conflicting_findings.map((cf: AnyRecord, idx: number) => (
              <div className="evidenceitem" style={{ paddingLeft: 0, paddingRight: 0 }} key={idx}>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                  <b>{cf.conflict_type}</b>
                  <span className="tag amber">{cf.severity}</span>
                </div>
                <p>{cf.summary}</p>
                <small className="mono">Agents: {(cf.agents || []).join(', ')}</small>
              </div>
            ))}
          </section>
        )}

        <section className="card" style={{ marginBottom: 16 }}>
          <div className="sectionhead">
            <div>
              <h2>Multi-Agent Execution Results</h2>
              <p>{detail.summary}</p>
            </div>
            {canWrite && (
              <div className="pillrow">
                <button
                  className="outline"
                  onClick={() =>
                    onAction(async () => {
                      setDetail(
                        await apiRequest(`/investigations/${detail.id}/reinvestigate`, {
                          method: 'POST',
                          body: JSON.stringify({ only_agents: rerunAgents }),
                        })
                      );
                    }, 'Selected agents re-executed and report version incremented.')
                  }
                >
                  <RefreshCw size={13} /> Rerun Selected Agents
                </button>
              </div>
            )}
          </div>
          {canWrite && (
            <div className="pillrow" style={{ padding: '0 18px 12px' }}>
              {ALL_AGENTS.map((ag) => (
                <label key={ag} style={{ display: 'inline-flex', alignItems: 'center', gap: 5, fontSize: 11, cursor: 'pointer' }}>
                  <input
                    type="checkbox"
                    style={{ width: 'auto' }}
                    checked={rerunAgents.includes(ag)}
                    onChange={(e) =>
                      setRerunAgents((prev) => (e.target.checked ? [...prev, ag] : prev.filter((x) => x !== ag)))
                    }
                  />
                  {ag}
                </label>
              ))}
            </div>
          )}
          {detail.agents?.map((a: AnyRecord) => (
            <div className="agentrow" key={a.id}>
              <div className="agentglyph">
                <Activity size={16} />
              </div>
              <div className="agentmain">
                <b>
                  {a.agent_name}{' '}
                  <span className="muted">
                    ({a.execution_time_ms ?? 0}ms · attempts: {a.attempt_count || 1} · {a.model_version || 'thadam-engine-v2'})
                  </span>
                </b>
                <small>{a.uncertainty || 'No uncertainty notes'}</small>
                {a.errors && <div className="disclaimer" style={{ margin: '4px 0 8px' }}>Error: {a.errors}</div>}
                <pre>{JSON.stringify(a.findings, null, 2)}</pre>
              </div>
              <span className={`tag ${statusTone(a.status)}`}>{a.status}</span>
            </div>
          ))}
        </section>

        <div className="grid two">
          <section className="card">
            <div className="sectionhead">
              <div>
                <h2>Claims &amp; Analyst Override</h2>
                <p>Decomposed claims and human adjudication overrides</p>
              </div>
            </div>
            {detail.claims?.length ? (
              detail.claims.map((cl: AnyRecord) => (
                <div className="evidenceitem" key={cl.id}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                    <b>{cl.claim_text}</b>
                    <span className={`tag ${statusTone(cl.verdict)}`}>{cl.verdict}</span>
                  </div>
                  <small>
                    Automated: {cl.automated_verdict}
                    {cl.override_verdict ? ` · Override: ${cl.override_verdict} (${cl.override_reason})` : ''}
                  </small>
                  {canReview && (
                    <button
                      className="textbtn"
                      onClick={() => {
                        setOverrideClaimId(cl.id);
                        setOverrideVerdict(cl.verdict);
                      }}
                    >
                      Override verdict
                    </button>
                  )}
                </div>
              ))
            ) : (
              <div className="empty">
                <p>No structured claims recorded yet.</p>
              </div>
            )}

            {overrideClaimId && canReview && (
              <div className="cardpad" style={{ borderTop: '1px solid var(--border)' }}>
                <h3 style={{ margin: '0 0 8px', fontSize: 13 }}>Override Claim {overrideClaimId}</h3>
                <div className="formstack">
                  <select value={overrideVerdict} onChange={(e) => setOverrideVerdict(e.target.value)}>
                    {['SUPPORTED', 'CONTRADICTED', 'PARTIALLY_SUPPORTED', 'MISLEADING', 'UNVERIFIED', 'INSUFFICIENT_EVIDENCE', 'OUTDATED_CONTEXT'].map(
                      (v) => (
                        <option key={v} value={v}>
                          {v}
                        </option>
                      )
                    )}
                  </select>
                  <input
                    placeholder="Mandatory audit rationale (min 5 chars)"
                    value={overrideReason}
                    onChange={(e) => setOverrideReason(e.target.value)}
                  />
                  <div className="pillrow">
                    <button
                      className="primary"
                      onClick={() =>
                        onAction(async () => {
                          const next = await apiRequest(`/investigations/${detail.id}/claims/${overrideClaimId}/override`, {
                            method: 'POST',
                            body: JSON.stringify({ verdict: overrideVerdict, reason: overrideReason }),
                          });
                          setDetail(next);
                          setOverrideClaimId('');
                          setOverrideReason('');
                        }, 'Claim verdict overridden and audited.')
                      }
                    >
                      Save Override
                    </button>
                    <button className="outline" onClick={() => setOverrideClaimId('')}>
                      Cancel
                    </button>
                  </div>
                </div>
              </div>
            )}
          </section>

          <section className="card">
            <div className="sectionhead">
              <div>
                <h2>Report Versions &amp; Signed Exports</h2>
                <p>{detail.reports?.length || 0} immutable report version(s)</p>
              </div>
              {canWrite && (
                <button
                  className="outline"
                  onClick={() =>
                    onAction(async () => {
                      await apiRequest(`/investigations/${detail.id}/reports`, {
                        method: 'POST',
                        body: JSON.stringify({ reason: 'Analyst-requested snapshot from persisted records' }),
                      });
                      setDetail(await apiRequest(`/investigations/${detail.id}`));
                    }, 'New signed report version generated.')
                  }
                >
                  Generate Report Version
                </button>
              )}
            </div>
            {detail.reports?.map((r: AnyRecord) => (
              <div className="evidenceitem" key={r.version}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                  <div>
                    <b>Report v{r.version}</b>
                    <small>
                      {r.change_reason} · {fmtDate(r.created_at)}
                    </small>
                  </div>
                  <div className="pillrow">
                    {(['pdf', 'docx', 'json', 'csv'] as const).map((fmt) => (
                      <button
                        key={fmt}
                        className="outline"
                        style={{ padding: '5px 9px', fontSize: 11 }}
                        onClick={() =>
                          onAction(() =>
                            apiDownload(
                              `/investigations/${detail.id}/reports/${r.version}/export?format=${fmt}`,
                              `${detail.id}_v${r.version}.${fmt}`
                            )
                          )
                        }
                      >
                        <Download size={12} /> {fmt.toUpperCase()}
                      </button>
                    ))}
                  </div>
                </div>
                {r.report_hash && <code className="mono">SHA-256: {r.report_hash}</code>}
              </div>
            ))}
          </section>
        </div>

        <div className="grid two" style={{ marginTop: 16 }}>
          <section className="card">
            <div className="sectionhead">
              <h2>Evidence Ledger ({detail.evidence?.length || 0})</h2>
            </div>
            {canWrite && (
              <form
                className="cardpad formstack"
                style={{ borderTop: '1px solid var(--border)' }}
                onSubmit={(e) => {
                  e.preventDefault();
                  onAction(async () => {
                    await apiRequest(`/investigations/${detail.id}/evidence`, {
                      method: 'POST',
                      body: JSON.stringify({
                        source_id: evSource,
                        observation: evObs,
                        reliability_information: evRel,
                        supports_claim: evStance === 'supports',
                        contradicts_claim: evStance === 'contradicts',
                      }),
                    });
                    setDetail(await apiRequest(`/investigations/${detail.id}/reinvestigate`, { method: 'POST' }));
                    setEvObs('');
                  }, 'Manual evidence stored and selective re-investigation completed.');
                }}
              >
                <b style={{ fontSize: 12 }}>Add Manual Evidence &amp; Re-investigate</b>
                <input value={evSource} onChange={(e) => setEvSource(e.target.value)} placeholder="Source ID" required />
                <textarea
                  value={evObs}
                  onChange={(e) => setEvObs(e.target.value)}
                  placeholder="Enter verified source excerpt or observation (min 8 chars)…"
                  required
                  minLength={8}
                />
                <input value={evRel} onChange={(e) => setEvRel(e.target.value)} placeholder="Reliability assessment" />
                <select value={evStance} onChange={(e) => setEvStance(e.target.value as any)}>
                  <option value="contradicts">Contradicts the claim</option>
                  <option value="supports">Supports the claim</option>
                  <option value="neutral">Neutral / context only</option>
                </select>
                <button className="primary" type="submit">
                  Add Evidence &amp; Rerun
                </button>
              </form>
            )}
            <div style={{ maxHeight: 360, overflowY: 'auto' }}>
              {detail.evidence?.map((e: AnyRecord) => (
                <div className="evidenceitem" key={e.id}>
                  <b>
                    {e.evidence_type} · <span className="muted">{e.agent_name}</span>
                  </b>
                  <small>{e.source_id} · {e.id}</small>
                  <p>{e.observation}</p>
                  <code>{e.evidence_hash}</code>
                </div>
              ))}
            </div>
            {canWrite && (detail.evidence?.length || 0) >= 2 && (
              <div className="cardpad formstack" style={{ borderTop: '1px solid var(--border)' }}>
                <b style={{ fontSize: 12 }}>Link Evidence Records</b>
                <div className="grid three" style={{ marginBottom: 0 }}>
                  <select value={linkSrcEv} onChange={(e) => setLinkSrcEv(e.target.value)}>
                    <option value="">Source evidence…</option>
                    {detail.evidence.map((e: AnyRecord) => (
                      <option key={e.id} value={e.id}>
                        {e.id} ({e.evidence_type})
                      </option>
                    ))}
                  </select>
                  <select value={linkRelType} onChange={(e) => setLinkRelType(e.target.value as any)}>
                    <option value="corroborates">corroborates</option>
                    <option value="contradicts">contradicts</option>
                    <option value="derived_from">derived_from</option>
                    <option value="references">references</option>
                  </select>
                  <select value={linkTgtEv} onChange={(e) => setLinkTgtEv(e.target.value)}>
                    <option value="">Target evidence…</option>
                    {detail.evidence.map((e: AnyRecord) => (
                      <option key={e.id} value={e.id}>
                        {e.id} ({e.evidence_type})
                      </option>
                    ))}
                  </select>
                </div>
                <button
                  className="outline"
                  type="button"
                  disabled={!linkSrcEv || !linkTgtEv || linkSrcEv === linkTgtEv}
                  onClick={() =>
                    onAction(async () => {
                      await apiRequest(`/investigations/${detail.id}/evidence/link`, {
                        method: 'POST',
                        body: JSON.stringify({
                          source_evidence_id: linkSrcEv,
                          target_evidence_id: linkTgtEv,
                          relationship_type: linkRelType,
                        }),
                      });
                      setDetail(await apiRequest(`/investigations/${detail.id}`));
                    }, 'Evidence relationship linked.')
                  }
                >
                  Link Evidence
                </button>
              </div>
            )}
          </section>

          <section className="card">
            <div className="sectionhead">
              <h2>Analyst Notes, Reviews &amp; Audit Timeline</h2>
            </div>
            {canReview && (
              <div className="cardpad formstack" style={{ borderTop: '1px solid var(--border)' }}>
                <b style={{ fontSize: 12 }}>Record Finding Disposition</b>
                <div className="grid two" style={{ marginBottom: 0 }}>
                  <select value={revTarget} onChange={(e) => setRevTarget(e.target.value)}>
                    <option value="overall">Overall Case</option>
                    {ALL_AGENTS.map((a) => (
                      <option key={a} value={a}>
                        {a}
                      </option>
                    ))}
                  </select>
                  <select value={revDisp} onChange={(e) => setRevDisp(e.target.value as any)}>
                    <option value="CONFIRMED">CONFIRMED</option>
                    <option value="REJECTED">REJECTED</option>
                    <option value="INCONCLUSIVE">INCONCLUSIVE</option>
                  </select>
                </div>
                <input
                  placeholder="Review rationale…"
                  value={revRationale}
                  onChange={(e) => setRevRationale(e.target.value)}
                />
                <button
                  className="outline"
                  onClick={() =>
                    onAction(async () => {
                      await apiRequest(`/investigations/${detail.id}/reviews`, {
                        method: 'POST',
                        body: JSON.stringify({
                          target_type: revTarget === 'overall' ? 'overall' : 'agent',
                          target_id: revTarget,
                          disposition: revDisp,
                          rationale: revRationale,
                        }),
                      });
                      setDetail(await apiRequest(`/investigations/${detail.id}`));
                      setRevRationale('');
                    }, 'Finding review recorded.')
                  }
                >
                  Save Finding Review
                </button>
              </div>
            )}
            {canWrite && (
              <div className="cardpad formstack" style={{ borderTop: '1px solid var(--border)' }}>
                <b style={{ fontSize: 12 }}>Add Analyst Note</b>
                <textarea
                  value={noteText}
                  onChange={(e) => setNoteText(e.target.value)}
                  placeholder="Document investigative reasoning or follow-up steps…"
                />
                <button
                  className="outline"
                  disabled={noteText.trim().length < 2}
                  onClick={() =>
                    onAction(async () => {
                      await apiRequest(`/investigations/${detail.id}/notes`, {
                        method: 'POST',
                        body: JSON.stringify({ content: noteText }),
                      });
                      setDetail(await apiRequest(`/investigations/${detail.id}`));
                      setNoteText('');
                    }, 'Analyst note saved.')
                  }
                >
                  Save Note
                </button>
              </div>
            )}
            <div style={{ maxHeight: 300, overflowY: 'auto' }}>
              {detail.reviews?.map((r: AnyRecord) => (
                <div className="evidenceitem" key={r.id}>
                  <span className={`tag ${statusTone(r.disposition)}`}>{r.disposition}</span>{' '}
                  <b style={{ display: 'inline', marginLeft: 6 }}>{r.target_id}</b>
                  <p>{r.rationale}</p>
                </div>
              ))}
              {detail.notes?.map((n: AnyRecord) => (
                <div className="evidenceitem" key={n.id}>
                  <b>Analyst Note · {fmtDate(n.created_at)}</b>
                  <p>{n.content}</p>
                </div>
              ))}
              {detail.timeline?.map((t: AnyRecord, idx: number) => (
                <div className="evidenceitem" key={idx}>
                  <b>
                    {t.event_type} {t.to_state ? `(${t.from_state || '—'} → ${t.to_state})` : ''}
                  </b>
                  <small>{fmtDate(t.created_at)}</small>
                  <code>{t.event_hash}</code>
                </div>
              ))}
            </div>
          </section>
        </div>
      </>
    );
  }

  return (
    <>
      <div className="pagehead">
        <div>
          <div className="eyebrow">CASE WORKSPACE / 02</div>
          <h1>Investigations</h1>
          <p>Create, manage, pause, resume, review, archive, and export forensic investigations.</p>
        </div>
        {canCreate && (
          <button className="primary" onClick={() => setShowCreate(true)}>
            <Plus size={15} /> New Investigation
          </button>
        )}
      </div>

      <div className="toolbar">
        <div className="search">
          <Search size={15} />
          <input
            placeholder="Search cases by ID, title, claim, or summary…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <div className="pillrow">
          <select style={{ width: 'auto' }} value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="">All statuses</option>
            {['DRAFT', 'SUBMITTED', 'QUEUED', 'PROCESSING', 'UNDER_REVIEW', 'COMPLETED', 'NEEDS_MORE_EVIDENCE', 'FAILED', 'CANCELLED'].map(
              (s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              )
            )}
          </select>
          <select style={{ width: 'auto' }} value={priorityFilter} onChange={(e) => setPriorityFilter(e.target.value)}>
            <option value="">All priorities</option>
            {['LOW', 'MEDIUM', 'HIGH', 'CRITICAL'].map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>
          <select style={{ width: 'auto' }} value={categoryFilter} onChange={(e) => setCategoryFilter(e.target.value)}>
            <option value="">All categories</option>
            {['media_authenticity', 'misinformation_claim', 'coordinated_campaign', 'provenance_audit'].map((cat) => (
              <option key={cat} value={cat}>
                {cat}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="card tablecard">
        <table>
          <thead>
            <tr>
              <th>Case</th>
              <th>Priority</th>
              <th>Status</th>
              <th>Media</th>
              <th>Claim Verdict</th>
              <th>Recommendation</th>
              <th>Created</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((c) => (
              <tr key={c.id} className="clickable" onClick={() => onOpenCase(c.id)}>
                <td>
                  <b>{c.title || c.id}</b>
                  <small className="mono">{c.id}</small>
                </td>
                <td>
                  <span className={`tag ${c.priority === 'CRITICAL' || c.priority === 'HIGH' ? 'red' : ''}`}>{c.priority}</span>
                </td>
                <td>
                  <span className={`tag ${statusTone(c.status)}`}>{c.status}</span>
                </td>
                <td>{c.media_assessment}</td>
                <td>
                  <span className={`tag ${statusTone(c.claim_verdict)}`}>{c.claim_verdict}</span>
                </td>
                <td>{c.recommendation}</td>
                <td>{fmtDate(c.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!filtered.length && (
          <div className="empty">
            <FileSearch size={24} />
            <p>No investigations match your filter.</p>
          </div>
        )}
      </div>

      {showCreate && (
        <div className="modalbackdrop" role="dialog" aria-modal="true" aria-label="Create Investigation">
          <div className="modal">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14 }}>
              <h2 style={{ margin: 0, fontFamily: 'Space Grotesk' }}>Launch New Investigation</h2>
              <button className="iconbtn" onClick={() => setShowCreate(false)}>
                <X size={16} />
              </button>
            </div>
            <form className="formstack" onSubmit={handleCreate}>
              <div className="field">
                <label>Investigation Title</label>
                <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Bridge Incident Video Verification" />
              </div>
              <div className="grid two" style={{ marginBottom: 0 }}>
                <div className="field">
                  <label>Category</label>
                  <select value={category} onChange={(e) => setCategory(e.target.value)}>
                    <option value="media_authenticity">Media Authenticity</option>
                    <option value="misinformation_claim">Misinformation Claim</option>
                    <option value="coordinated_campaign">Coordinated Campaign</option>
                    <option value="provenance_audit">Provenance Audit</option>
                  </select>
                </div>
                <div className="field">
                  <label>Priority</label>
                  <select value={priority} onChange={(e) => setPriority(e.target.value)}>
                    <option value="LOW">LOW</option>
                    <option value="MEDIUM">MEDIUM</option>
                    <option value="HIGH">HIGH</option>
                    <option value="CRITICAL">CRITICAL</option>
                  </select>
                </div>
              </div>
              <div className="field">
                <label>Textual Claim to Verify</label>
                <textarea
                  value={submittedClaim}
                  onChange={(e) => setSubmittedClaim(e.target.value)}
                  placeholder="Enter factual claim or caption…"
                />
              </div>
              <div className="field">
                <label>Public URL (SSRF-validated, optional)</label>
                <input value={submittedUrl} onChange={(e) => setSubmittedUrl(e.target.value)} placeholder="https://example.org/article" />
              </div>
              <div className="grid two" style={{ marginBottom: 0 }}>
                <div className="field">
                  <label>Attach Uploaded Media (optional)</label>
                  <select value={selectedMediaId} onChange={(e) => setSelectedMediaId(e.target.value)}>
                    <option value="">None</option>
                    {mediaList.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.filename} ({m.media_kind})
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label>Or Upload New Media File</label>
                  <input
                    type="file"
                    accept="image/*,video/*,audio/*"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) handleInlineUpload(f);
                    }}
                  />
                </div>
              </div>
              <div className="grid two" style={{ marginBottom: 0 }}>
                <div className="field">
                  <label>Assign Investigator</label>
                  <select value={assigneeId} onChange={(e) => setAssigneeId(e.target.value)}>
                    <option value="">Default (Creator)</option>
                    {userDirectory.map((u) => (
                      <option key={u.id} value={u.id}>
                        {u.full_name} ({u.role})
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label>Link SimuSocial Post (optional)</label>
                  <select value={selectedPostId} onChange={(e) => setSelectedPostId(e.target.value)}>
                    <option value="">None</option>
                    {feed.slice(0, 60).map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.id} · {p.caption.slice(0, 45)}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div className="field">
                <label>Description / Context</label>
                <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Optional analyst intake notes" />
              </div>
              <div className="pillrow">
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12 }}>
                  <input
                    type="checkbox"
                    style={{ width: 'auto' }}
                    checked={startImmediately}
                    onChange={(e) => setStartImmediately(e.target.checked)}
                  />
                  Start analysis immediately (uncheck to save as Draft)
                </label>
                {startImmediately && (
                  <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12 }}>
                    <input
                      type="checkbox"
                      style={{ width: 'auto' }}
                      checked={asyncMode}
                      onChange={(e) => setAsyncMode(e.target.checked)}
                    />
                    Run asynchronously with live SSE progress
                  </label>
                )}
              </div>
              <button className="primary full" type="submit">
                Create Investigation
              </button>
            </form>
          </div>
        </div>
      )}
    </>
  );
}
