import { useEffect, useState } from 'react';
import { ArrowLeft, CheckCircle2, ChevronDown, ChevronRight, Clock, Download, AlertTriangle } from 'lucide-react';
import { API_ROOT, apiRequest, getStoredTokens } from '../api';
import { statusLabel } from './SimpleHomeView';

interface InvestigationResultsViewProps {
  investigationId: string;
  onBack: () => void;
}

const STAGES = [
  'Content received',
  'Checking submitted media',
  'Running available analysis',
  'Reviewing evidence',
  'Preparing results',
];

function mapOverallResult(detail: any): { label: string; tone: 'green' | 'amber' | 'red' | 'gray'; summary: string } {
  const agentRuns: any[] = Array.isArray(detail?.agents)
    ? detail.agents
    : Array.isArray(detail?.agent_executions)
      ? detail.agent_executions
      : [];
  const visualRun = agentRuns.find((a: any) => (a.agent_name || '').toLowerCase().includes('visual'));
  const claimRun = agentRuns.find((a: any) => (a.agent_name || '').toLowerCase().includes('claim'));
  const visualResult = (visualRun?.findings?.result || '').toUpperCase();
  const claimVerdict = (claimRun?.findings?.verdict || '').toUpperCase();
  const rawVerdict = (detail?.verdict || detail?.assessment || '').toUpperCase();
  const effectiveClaim = claimVerdict && claimVerdict !== 'INSUFFICIENT_EVIDENCE' ? claimVerdict : '';
  const verdict = (rawVerdict && rawVerdict !== 'INSUFFICIENT_EVIDENCE' ? rawVerdict : effectiveClaim || visualResult || claimVerdict || rawVerdict).toUpperCase();
  const status = (detail?.status || '').toUpperCase();

  if (['QUEUED', 'PENDING', 'RUNNING', 'IN_PROGRESS'].includes(status)) {
    return {
      label: 'Analysis in progress',
      tone: 'gray',
      summary: 'THADAM is currently examining your submitted content. You can leave this page and return later.',
    };
  }
  if (verdict.includes('AUTHENTIC') || verdict.includes('LIKELY_REAL') || verdict.includes('SUPPORTED') || verdict.includes('NO_MANIPULATION_DETECTED') || verdict.includes('LIKELY_HUMAN_WRITTEN')) {
    return {
      label: 'Evidence supports authenticity.',
      tone: 'green',
      summary: detail?.summary || 'The available checks did not find strong signs of manipulation.',
    };
  }
  if (verdict.includes('MANIPULATED') || verdict.includes('FAKE') || verdict.includes('SYNTHETIC') || verdict.includes('SUSPICIOUS') || verdict.includes('LIKELY_AI_GENERATED')) {
    return {
      label: 'Signs of possible manipulation.',
      tone: 'red',
      summary: detail?.summary || 'One or more checks detected indicators that warrant caution.',
    };
  }
  if (verdict.includes('CONFLICT')) {
    return {
      label: 'Conflicting evidence.',
      tone: 'amber',
      summary: detail?.summary || 'Different checks produced mixed signals that require human review.',
    };
  }
  if (verdict.includes('INSUFFICIENT') || verdict.includes('INCONCLUSIVE')) {
    return {
      label: 'Not enough information.',
      tone: 'gray',
      summary: detail?.summary || 'There was not enough verifiable information to reach a conclusion.',
    };
  }
  return {
    label: 'Unable to reach a reliable conclusion.',
    tone: 'gray',
    summary: detail?.summary || 'The available evidence does not support a definitive conclusion.',
  };
}

function friendlyAgentName(name: string): string {
  const n = (name || '').toLowerCase();
  if (n.includes('visual') || n.includes('image') || n.includes('video')) return 'Image and video checks';
  if (n.includes('audio')) return 'Audio checks';
  if (n.includes('claim')) return 'Check the information (Claim verification)';
  if (n.includes('provenance')) return 'Original file information';
  if (n.includes('social') || n.includes('propagation')) return 'How the content spreads';
  if (n.includes('orchestrator')) return 'Analysis coordinator';
  return name;
}

export function InvestigationResultsView({ investigationId, onBack }: InvestigationResultsViewProps) {
  const [detail, setDetail] = useState<any>(null);
  const [evidence, setEvidence] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showAdvanced, setShowAdvanced] = useState(false);

  const loadData = async () => {
    try {
      const inv = await apiRequest<any>(`/investigations/${investigationId}`);
      setDetail(inv);
      if (Array.isArray(inv?.evidence)) {
        setEvidence(inv.evidence);
      } else {
        const ev = await apiRequest<any[]>(`/evidence?investigation_id=${investigationId}&limit=100`).catch(() => []);
        setEvidence(Array.isArray(ev) ? ev : []);
      }
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load investigation details.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setLoading(true);
    loadData();
  }, [investigationId]);

  useEffect(() => {
    const s = (detail?.status || '').toUpperCase();
    if (!['QUEUED', 'PENDING', 'RUNNING', 'IN_PROGRESS'].includes(s)) return;
    const timer = setInterval(loadData, 4000);
    return () => clearInterval(timer);
  }, [detail?.status, investigationId]);

  const downloadReport = async (format: 'pdf' | 'markdown' | 'json') => {
    const { access } = getStoredTokens();
    let version = Array.isArray(detail?.reports) && detail.reports.length > 0
      ? detail.reports[detail.reports.length - 1].version
      : null;

    if (!version) {
      try {
        const created = await apiRequest<{ version: number }>(`/investigations/${investigationId}/reports`, {
          method: 'POST',
        });
        version = created.version;
      } catch {
        alert('Report could not be generated yet.');
        return;
      }
    }

    const url = `${API_ROOT}/api/v1/investigations/${investigationId}/reports/${version}/export?format=${format}`;
    const resp = await fetch(url, {
      credentials: 'include',
      headers: access ? { Authorization: `Bearer ${access}` } : {},
    });
    if (!resp.ok) {
      alert('Report is not ready yet or could not be downloaded.');
      return;
    }
    const blob = await resp.blob();
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `thadam-report-${investigationId}.${format === 'markdown' ? 'md' : format}`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  if (loading) {
    return <div className="card">Loading investigation results...</div>;
  }

  if (error || !detail) {
    return (
      <div className="card">
        <p style={{ color: 'var(--danger)', marginTop: 0 }}>{error || 'Investigation not found.'}</p>
        <button className="btn btn-secondary" onClick={onBack}>
          <ArrowLeft size={16} /> Back
        </button>
      </div>
    );
  }

  const st = statusLabel(detail.status);
  const isRunning = ['QUEUED', 'PENDING', 'RUNNING', 'IN_PROGRESS'].includes((detail.status || '').toUpperCase());
  const overall = mapOverallResult(detail);
  const agentRuns: any[] = Array.isArray(detail.agents)
    ? detail.agents
    : Array.isArray(detail.agent_executions)
      ? detail.agent_executions
      : [];
  const activeStageIndex = isRunning ? (agentRuns.length > 0 ? 2 : 1) : 4;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <button className="btn btn-secondary" onClick={onBack}>
          <ArrowLeft size={16} /> Back to My Investigations
        </button>
        <span className={`badge badge-${st.tone}`}>{st.text}</span>
      </div>

      <div>
        <h1 style={{ margin: 0, fontSize: '1.5rem', fontWeight: 700 }}>{detail.title || 'Investigation Results'}</h1>
        {detail.description && <p style={{ margin: '6px 0 0', color: 'var(--text-muted)' }}>{detail.description}</p>}
      </div>

      {/* Progress Section */}
      {isRunning && (
        <div className="card">
          <h2 style={{ margin: '0 0 12px', fontSize: '1.1rem' }}>Analysis Progress</h2>
          <p style={{ margin: '0 0 16px', color: 'var(--text-muted)', fontSize: '0.92rem' }}>
            You can leave this page and return later without losing your investigation.
          </p>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {STAGES.map((stage, idx) => {
              const done = idx < activeStageIndex;
              const current = idx === activeStageIndex;
              return (
                <div key={stage} style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                  {done ? (
                    <CheckCircle2 size={18} style={{ color: 'var(--success)' }} />
                  ) : current ? (
                    <Clock size={18} style={{ color: 'var(--primary)' }} />
                  ) : (
                    <Clock size={18} style={{ color: 'var(--text-subtle)', opacity: 0.4 }} />
                  )}
                  <span style={{ fontWeight: current ? 600 : 400, color: done || current ? 'var(--text)' : 'var(--text-subtle)' }}>
                    {idx + 1}. {stage}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* A. Overall Result */}
      <div className="card">
        <h2 style={{ margin: '0 0 10px', fontSize: '1.1rem' }}>Overall Result</h2>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 8 }}>
          <span className={`badge badge-${overall.tone}`} style={{ fontSize: '0.9rem', padding: '6px 12px' }}>
            {overall.label}
          </span>
        </div>
        <p style={{ margin: 0, color: 'var(--text-muted)' }}>{overall.summary}</p>
      </div>

      {/* B. What did THADAM check? */}
      {agentRuns.length > 0 && (
        <div className="card">
          <h2 style={{ margin: '0 0 12px', fontSize: '1.1rem' }}>What did THADAM check?</h2>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {agentRuns.map((run: any) => {
              const failed = (run.status || '').toUpperCase() === 'FAILED';
              const interp = run.findings?.interpretation;
              return (
                <div key={run.id || run.agent_name} className="card-muted" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
                  <div>
                    <div style={{ fontWeight: 600 }}>{friendlyAgentName(run.agent_name)}</div>
                    {failed ? (
                      <div style={{ fontSize: '0.85rem', color: 'var(--danger)' }}>
                        This check could not be completed.
                      </div>
                    ) : interp ? (
                      <div style={{ fontSize: '0.88rem', color: 'var(--text-muted)', marginTop: 4 }}>
                        {interp}
                      </div>
                    ) : null}
                  </div>
                  <span className={`badge badge-${failed ? 'red' : 'green'}`}>
                    {failed ? 'Unavailable' : 'Checked'}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* C & D. Important Findings & Supporting Evidence */}
      <div className="card">
        <h2 style={{ margin: '0 0 12px', fontSize: '1.1rem' }}>Important Findings & Supporting Evidence</h2>
        {evidence.length === 0 ? (
          <p style={{ margin: 0, color: 'var(--text-muted)' }}>
            No supporting evidence items have been recorded yet.
          </p>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {evidence.map((item: any) => (
              <div key={item.id} className="card-muted">
                <div style={{ fontWeight: 600 }}>{item.evidence_type || 'Evidence Item'}</div>
                <p style={{ margin: '6px 0', color: 'var(--text)' }}>{item.observation}</p>
                <div style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>
                  {item.reliability_information && <span>Reliability: {item.reliability_information} • </span>}
                  {item.source_url && <span>Source: {item.source_url}</span>}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* E. What should I do next? */}
      <div className="card">
        <h2 style={{ margin: '0 0 10px', fontSize: '1.1rem' }}>What should I do next?</h2>
        <ul style={{ margin: 0, paddingLeft: 20, color: 'var(--text-muted)', display: 'flex', flexDirection: 'column', gap: 6 }}>
          {overall.tone === 'red' ? (
            <>
              <li>Treat this content with caution before sharing it further.</li>
              <li>Check whether trusted news organizations or original sources have published the same material.</li>
            </>
          ) : overall.tone === 'green' ? (
            <>
              <li>No strong signs of manipulation were found, though you should still consider the source and context.</li>
            </>
          ) : (
            <>
              <li>Look for additional context, such as the original publisher or unedited source file.</li>
              <li>Avoid drawing a final conclusion from a single automated check alone.</li>
            </>
          )}
        </ul>
      </div>

      {/* F. Download Report */}
      <div className="card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <div>
          <h2 style={{ margin: 0, fontSize: '1.1rem' }}>Download Report</h2>
          <p style={{ margin: '4px 0 0', fontSize: '0.9rem', color: 'var(--text-muted)' }}>
            Save a copy of this investigation summary and its supporting evidence.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <button className="btn btn-primary" onClick={() => downloadReport('pdf')}>
            <Download size={16} /> Download PDF
          </button>
          <button className="btn btn-secondary" onClick={() => downloadReport('markdown')}>
            Markdown
          </button>
          <button className="btn btn-secondary" onClick={() => downloadReport('json')}>
            JSON
          </button>
        </div>
      </div>

      {/* Collapsible Advanced Details */}
      <div className="card">
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => setShowAdvanced(!showAdvanced)}
          style={{ width: '100%', justifyContent: 'space-between' }}
        >
          <span>Technical Details (Model Scores, Forensic Trace & Metadata)</span>
          {showAdvanced ? <ChevronDown size={18} /> : <ChevronRight size={18} />}
        </button>
        {showAdvanced && (
          <div style={{ marginTop: 16, display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div className="card-muted" style={{ fontSize: '0.88rem' }}>
              <div><strong>Investigation ID:</strong> {detail.id}</div>
              <div><strong>Raw Status:</strong> {detail.status}</div>
              {detail.verdict && <div><strong>Raw Verdict:</strong> {detail.verdict}</div>}
              {detail.confidence !== undefined && detail.confidence !== null && (
                <div><strong>Confidence:</strong> {detail.confidence}</div>
              )}
            </div>
            {agentRuns.length > 0 && (
              <pre style={{ margin: 0, padding: 12, background: '#f1f5f9', borderRadius: 8, overflowX: 'auto', fontSize: '0.8rem' }}>
                {JSON.stringify(agentRuns, null, 2)}
              </pre>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
