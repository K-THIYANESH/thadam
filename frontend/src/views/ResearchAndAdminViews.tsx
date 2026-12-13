import { useEffect, useState } from 'react';
import {
  Activity,
  BarChart3,
  FileSearch,
  FlaskConical,
  GitBranch,
  Pause,
  Play,
  RefreshCw,
  Search,
  ShieldCheck,
  UserPlus,
  Users,
} from 'lucide-react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { apiRequest, fmtDate } from '../api';
import { PropagationGraph } from '../components/PropagationGraph';
import type { AnyRecord, UserProfile } from '../types';

export function SimuSocialView({
  user,
  feed,
  scenarios,
  simStatus,
  onAction,
  onInvestigatePost,
}: {
  user: UserProfile;
  feed: AnyRecord[];
  scenarios: AnyRecord[];
  simStatus: AnyRecord;
  onAction: (fn: () => Promise<any>, message?: string) => Promise<any>;
  onInvestigatePost: (postId: string) => Promise<void>;
}) {
  const [search, setSearch] = useState('');
  const [scenario, setScenario] = useState('scenario_09');
  const [simSeed, setSimSeed] = useState<number>(simStatus.seed || 20261129);
  const [injectCaption, setInjectCaption] = useState('Simulated post claiming infrastructure disruption requiring independent verification.');
  const [eventType, setEventType] = useState('INJECTED');
  const [compareA, setCompareA] = useState('scenario_01');
  const [compareB, setCompareB] = useState('scenario_09');
  const [comparison, setComparison] = useState<AnyRecord | null>(null);
  const [simGraph, setSimGraph] = useState<AnyRecord | null>(null);
  const [agentAnalysis, setAgentAnalysis] = useState<AnyRecord | null>(null);
  const [experiments, setExperiments] = useState<AnyRecord[]>([]);
  const [expName, setExpName] = useState('Baseline Cascade Run');
  const [genAcctCount, setGenAcctCount] = useState(5);
  const [cfgPostCount, setCfgPostCount] = useState(12);
  const [cfgBranching, setCfgBranching] = useState(3);
  const [cfgBurstSec, setCfgBurstSec] = useState(240);
  const [cfgClaim, setCfgClaim] = useState('Synthetic rumor claiming emergency transit shutdown near Central Station.');

  const loadExperiments = async () => {
    try {
      setExperiments(await apiRequest('/simulation/experiments'));
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    loadExperiments();
  }, []);

  const canManageSim = user.permissions.includes('simulation:manage');
  const filtered = feed.filter((p) =>
    `${p.caption} ${p.handle} ${p.scenario_id}`.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <>
      <div className="pagehead">
        <div>
          <div className="eyebrow">SYNTHETIC RESEARCH ENVIRONMENT / 11</div>
          <h1>SimuSocial Simulator</h1>
          <p>Controlled synthetic propagation environment. Explicitly separated from real-world evidence.</p>
        </div>
        <div className="headactions">
          <span className="tag purple">SYNTHETIC DATA ONLY · SEED {simStatus.seed || 20261129}</span>
          {canManageSim && (
            <button
              className="outline"
              onClick={() => onAction(() => apiRequest(`/simulation/reset?seed=${simSeed}`, { method: 'POST' }), 'SimuSocial dataset reset.')}
            >
              <RefreshCw size={14} /> Reset Dataset
            </button>
          )}
        </div>
      </div>

      <div className="disclaimer" style={{ margin: '0 0 16px' }}>
        <b>SYNTHETIC ENVIRONMENT NOTICE:</b> All SimuSocial accounts, posts, engagement counts, and propagation graphs are
        deterministically generated synthetic fixtures. Never treat simulated cascades as real-world social media observations.
      </div>

      <div className="grid two">
        <section className="card cardpad">
          <h2 style={{ margin: '0 0 10px' }}>Simulation Controls &amp; Event Injection</h2>
          <div className="pillrow" style={{ marginBottom: 12 }}>
            <span className={`tag ${simStatus.status === 'RUNNING' ? 'green' : 'amber'}`}>{simStatus.status}</span>
            <span className="tag">Ticks: {simStatus.ticks ?? 0}</span>
            {canManageSim && (
              <>
                <input
                  type="number"
                  style={{ width: 110 }}
                  value={simSeed}
                  onChange={(e) => setSimSeed(Number(e.target.value) || 20261129)}
                  title="Deterministic RNG Seed"
                />
                <select
                  style={{ width: 'auto' }}
                  value={simStatus.speed}
                  onChange={(e) =>
                    onAction(() =>
                      apiRequest('/simulation/start', {
                        method: 'POST',
                        body: JSON.stringify({ speed: Number(e.target.value), seed: simSeed }),
                      })
                    )
                  }
                >
                  <option value={0.5}>0.5×</option>
                  <option value={1}>1×</option>
                  <option value={2}>2×</option>
                  <option value={4}>4×</option>
                </select>
                <button
                  className="outline"
                  onClick={() =>
                    onAction(
                      () =>
                        apiRequest(simStatus.status === 'RUNNING' ? '/simulation/pause' : '/simulation/resume', {
                          method: 'POST',
                        }),
                      simStatus.status === 'RUNNING' ? 'Simulation paused.' : 'Simulation resumed.'
                    )
                  }
                >
                  {simStatus.status === 'RUNNING' ? <Pause size={13} /> : <Play size={13} />}
                  {simStatus.status === 'RUNNING' ? 'Pause' : 'Start / Resume'}
                </button>
                <button className="outline" onClick={() => onAction(() => apiRequest('/simulation/tick', { method: 'POST' }))}>
                  Step Tick
                </button>
              </>
            )}
          </div>
          {canManageSim && (
            <div className="formstack">
              <div className="grid two" style={{ marginBottom: 0 }}>
                <select value={scenario} onChange={(e) => setScenario(e.target.value)}>
                  {scenarios.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.id} · {s.name}
                    </option>
                  ))}
                </select>
                <select value={eventType} onChange={(e) => setEventType(e.target.value)}>
                  <option value="INJECTED">INJECTED</option>
                  <option value="PUBLISH">PUBLISH</option>
                  <option value="REPOST">REPOST</option>
                  <option value="COORDINATED_BURST">COORDINATED_BURST</option>
                </select>
              </div>
              <textarea value={injectCaption} onChange={(e) => setInjectCaption(e.target.value)} />
              <div className="pillrow">
                <button
                  className="primary"
                  onClick={() =>
                    onAction(
                      () =>
                        apiRequest('/simulation/inject', {
                          method: 'POST',
                          body: JSON.stringify({ scenario_id: scenario, caption: injectCaption, event_type: eventType }),
                        }),
                      'Synthetic event injected into SimuSocial.'
                    )
                  }
                >
                  Inject Synthetic Event
                </button>
                <button
                  className="outline"
                  onClick={() =>
                    onAction(async () => {
                      setSimGraph(await apiRequest(`/graph?scenario_id=${encodeURIComponent(scenario)}`));
                      setAgentAnalysis(await apiRequest(`/simulation/scenarios/${encodeURIComponent(scenario)}/analyze`, { method: 'POST' }));
                    }, `Analyzed synthetic scenario ${scenario}.`)
                  }
                >
                  <GitBranch size={13} /> Visualize &amp; Agent-Analyze Scenario
                </button>
              </div>
            </div>
          )}
        </section>

        <section className="card cardpad">
          <h2 style={{ margin: '0 0 10px' }}>Synthetic Account &amp; Network Configuration</h2>
          {canManageSim ? (
            <div className="formstack">
              <div className="pillrow" style={{ alignItems: 'center' }}>
                <input
                  type="number"
                  min={1}
                  max={50}
                  style={{ width: 90 }}
                  value={genAcctCount}
                  onChange={(e) => setGenAcctCount(Number(e.target.value) || 5)}
                />
                <button
                  className="outline"
                  onClick={() =>
                    onAction(
                      () =>
                        apiRequest('/simulation/accounts/generate', {
                          method: 'POST',
                          body: JSON.stringify({ count: genAcctCount, seed: simSeed }),
                        }),
                      `Generated ${genAcctCount} synthetic accounts (seed ${simSeed}).`
                    )
                  }
                >
                  <UserPlus size={13} /> Generate Synthetic Accounts
                </button>
              </div>
              <div className="grid three" style={{ marginBottom: 0 }}>
                <div className="field">
                  <label>Posts</label>
                  <input type="number" min={3} max={80} value={cfgPostCount} onChange={(e) => setCfgPostCount(Number(e.target.value) || 12)} />
                </div>
                <div className="field">
                  <label>Branching</label>
                  <input type="number" min={1} max={10} value={cfgBranching} onChange={(e) => setCfgBranching(Number(e.target.value) || 3)} />
                </div>
                <div className="field">
                  <label>Burst Window (s)</label>
                  <input type="number" min={30} max={86400} value={cfgBurstSec} onChange={(e) => setCfgBurstSec(Number(e.target.value) || 240)} />
                </div>
              </div>
              <input value={cfgClaim} onChange={(e) => setCfgClaim(e.target.value)} placeholder="Synthetic misinformation scenario claim template" />
              <button
                className="outline"
                onClick={() =>
                  onAction(async () => {
                    await apiRequest('/simulation/scenarios/configure', {
                      method: 'POST',
                      body: JSON.stringify({
                        scenario_id: scenario,
                        seed: simSeed,
                        post_count: cfgPostCount,
                        branching_factor: cfgBranching,
                        burst_window_seconds: cfgBurstSec,
                        claim_template: cfgClaim,
                      }),
                    });
                    setSimGraph(await apiRequest(`/graph?scenario_id=${encodeURIComponent(scenario)}`));
                  }, `Configured synthetic propagation network for ${scenario}.`)
                }
              >
                Synthesize Configurable Network ({scenario})
              </button>
            </div>
          ) : (
            <div className="disclaimer">Role '{user.role}' has read-only access to SimuSocial.</div>
          )}
        </section>
      </div>

      {(simGraph || agentAnalysis) && (
        <section className="card" style={{ marginBottom: 16 }}>
          <div className="sectionhead">
            <div>
              <h2>Synthetic Network &amp; Agent Analysis: {scenario}</h2>
              <p>{agentAnalysis?.disclaimer || 'Synthetic simulation graph'}</p>
            </div>
            <span className="tag purple">SYNTHETIC OUTPUT</span>
          </div>
          {simGraph && <PropagationGraph data={simGraph} />}
          {agentAnalysis && (
            <div className="grid two" style={{ padding: '0 18px 16px', marginBottom: 0 }}>
              <div className="footnote" style={{ margin: 0 }}>
                <b>Social Propagation Agent (Synthetic):</b> Risk={agentAnalysis.propagation?.findings?.coordination_risk} · Depth=
                {agentAnalysis.propagation?.findings?.max_cascade_depth} · Communities={agentAnalysis.propagation?.findings?.community_count}
              </div>
              <div className="footnote" style={{ margin: 0 }}>
                <b>Claim Verification Agent (Synthetic):</b> Verdict={agentAnalysis.claim_verification?.findings?.verdict} · Supports=
                {agentAnalysis.claim_verification?.findings?.supporting_evidence} · Contradicts=
                {agentAnalysis.claim_verification?.findings?.contradicting_evidence}
              </div>
            </div>
          )}
        </section>
      )}

      <div className="grid two">
        <section className="card cardpad">
          <h2 style={{ margin: '0 0 10px' }}>Scenario Comparison (Synthetic)</h2>
          <div className="grid two" style={{ marginBottom: 10 }}>
            <select value={compareA} onChange={(e) => setCompareA(e.target.value)}>
              {scenarios.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.id}
                </option>
              ))}
            </select>
            <select value={compareB} onChange={(e) => setCompareB(e.target.value)}>
              {scenarios.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.id}
                </option>
              ))}
            </select>
          </div>
          <button
            className="outline full"
            onClick={() =>
              onAction(async () => {
                setComparison(await apiRequest(`/simulation/compare?a=${compareA}&b=${compareB}`));
              })
            }
          >
            Compare Scenarios
          </button>
          {comparison && (
            <div className="grid two" style={{ marginTop: 12, marginBottom: 0 }}>
              {[comparison.scenario_a, comparison.scenario_b].map((sc: AnyRecord) => (
                <div key={sc.id} style={{ border: '1px solid var(--border)', borderRadius: 8, padding: 10 }}>
                  <b>{sc.id} (SYNTHETIC)</b>
                  <div className="muted">Posts: {sc.metrics.post_count} · Depth: {sc.metrics.max_cascade_depth}</div>
                  <div className="muted">Span: {sc.metrics.observed_span_seconds}s</div>
                  <span className="tag" style={{ marginTop: 6 }}>{sc.metrics.coordination_risk}</span>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="card cardpad">
          <h2 style={{ margin: '0 0 10px' }}>Experiment History ({experiments.length})</h2>
          {canManageSim && (
            <div className="pillrow" style={{ marginBottom: 10 }}>
              <input value={expName} onChange={(e) => setExpName(e.target.value)} placeholder="Experiment label" style={{ flex: 1 }} />
              <button
                className="primary"
                onClick={() =>
                  onAction(async () => {
                    await apiRequest('/simulation/experiments', {
                      method: 'POST',
                      body: JSON.stringify({
                        scenario_id: scenario,
                        name: expName,
                        seed: simSeed,
                        config: { post_count: cfgPostCount, branching_factor: cfgBranching, burst_window_seconds: cfgBurstSec },
                      }),
                    });
                    await loadExperiments();
                  }, 'Experiment snapshot saved.')
                }
              >
                Save Experiment
              </button>
            </div>
          )}
          <div style={{ maxHeight: 190, overflowY: 'auto' }}>
            {experiments.map((ex) => (
              <div className="evidenceitem" style={{ paddingLeft: 0, paddingRight: 0 }} key={ex.id}>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                  <b>{ex.name} ({ex.scenario_id})</b>
                  <span className="tag purple">SEED {ex.seed}</span>
                </div>
                <small>
                  Ticks={ex.ticks_executed} · Posts={ex.metrics?.post_count ?? '—'} · Risk={ex.metrics?.coordination_risk ?? '—'} · {fmtDate(ex.created_at)}
                </small>
              </div>
            ))}
            {!experiments.length && <p className="muted">No simulation experiments saved yet.</p>}
          </div>
        </section>
      </div>

      <div className="toolbar">
        <div className="search">
          <Search size={15} />
          <input placeholder="Search synthetic feed…" value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <span className="muted">{filtered.length} synthetic posts</span>
      </div>

      <div className="feedgrid">
        {filtered.slice(0, 60).map((p) => (
          <article className="postcard card" key={p.id}>
            <div className="posttop">
              <div className="avatar small">{(p.handle || 'OB').slice(0, 2).toUpperCase()}</div>
              <div>
                <b>@{p.handle}</b>
                <small>
                  SYNTHETIC · {fmtDate(p.created_at)}
                </small>
              </div>
              <span className="tag purple">{p.scenario_id}</span>
            </div>
            <p>{p.caption}</p>
            <div className="postmeta">
              {canManageSim ? (
                <>
                  <button onClick={() => onAction(() => apiRequest(`/posts/${p.id}/engage`, { method: 'POST', body: JSON.stringify({ action: 'like' }) }))}>
                    ♡ {p.likes}
                  </button>
                  <button onClick={() => onAction(() => apiRequest(`/posts/${p.id}/engage`, { method: 'POST', body: JSON.stringify({ action: 'repost' }) }))}>
                    ↗ {p.shares}
                  </button>
                </>
              ) : (
                <span>♡ {p.likes} · ↗ {p.shares}</span>
              )}
              <span>▤ {p.comments}</span>
            </div>
            <button className="primary full" onClick={() => onInvestigatePost(p.id)}>
              <FileSearch size={14} /> Investigate Post
            </button>
          </article>
        ))}
      </div>
    </>
  );
}

export function AnalyticsView({
  user,
  analytics,
  evalDatasets,
  evalRuns,
  onRefresh,
  onAction,
}: {
  user: UserProfile;
  analytics: AnyRecord;
  evalDatasets: AnyRecord[];
  evalRuns: AnyRecord[];
  onRefresh: () => Promise<void>;
  onAction: (fn: () => Promise<any>, message?: string) => Promise<any>;
}) {
  const [dsName, setDsName] = useState('CustomBenchmark');
  const [dsVersion, setDsVersion] = useState('1.0');
  const [dsSplit, setDsSplit] = useState('test');
  const [dsProv, setDsProv] = useState('Analyst-curated benchmark dataset');
  const [dsRecords, setDsRecords] = useState(
    JSON.stringify(
      [
        { sample_id: 's1', label: 0, sha256: 'hash1' },
        { sample_id: 's2', label: 1, sha256: 'hash2' },
        { sample_id: 's3', label: 1, sha256: 'hash3' },
        { sample_id: 's4', label: 0, sha256: 'hash4' },
      ],
      null,
      2
    )
  );
  const [selectedDs, setSelectedDs] = useState(evalDatasets[0]?.id || '');
  const [modelName, setModelName] = useState('unconfigured');
  const [modelVersion, setModelVersion] = useState('1.0');
  const [predsJson, setPredsJson] = useState('');
  const [selectedRun, setSelectedRun] = useState<AnyRecord | null>(null);
  const [compareIds, setCompareIds] = useState<string[]>([]);

  const canEval = user.permissions.includes('evaluation:run');

  const handleDatasetFile = async (file: File) => {
    const txt = await file.text();
    if (file.name.toLowerCase().endsWith('.csv')) {
      const lines = txt.trim().split(/\r?\n/);
      const headers = lines[0].split(',').map((h) => h.trim().toLowerCase());
      const recs = lines.slice(1).filter(Boolean).map((line, i) => {
        const cols = line.split(',');
        const row: AnyRecord = {};
        headers.forEach((h, idx) => { row[h] = (cols[idx] || '').trim(); });
        return {
          sample_id: row.sample_id || row.id || `row_${i + 1}`,
          label: Number(row.label ?? 0),
          text: row.text || undefined,
          sha256: row.sha256 || undefined,
          note: row.note || '',
        };
      });
      setDsRecords(JSON.stringify(recs, null, 2));
    } else {
      setDsRecords(txt);
    }
  };

  const comparedRuns = evalRuns.filter((r) => compareIds.includes(r.id));

  return (
    <>
      <div className="pagehead">
        <div>
          <div className="eyebrow">ANALYTICS &amp; BENCHMARK EVALUATION / 12</div>
          <h1>Analytics &amp; Model Evaluation</h1>
          <p>Live database metrics and scientifically grounded Precision/Recall/F1/ROC-AUC evaluation with leakage checks.</p>
        </div>
        <button className="outline" onClick={() => onAction(onRefresh)}>
          <RefreshCw size={14} /> Refresh
        </button>
      </div>

      <div className="metricgrid">
        <div className="metric card">
          <span>Investigations</span>
          <strong>{analytics.investigation_count ?? '—'}</strong>
        </div>
        <div className="metric card">
          <span>Evidence Records</span>
          <strong>{analytics.evidence_count ?? '—'}</strong>
        </div>
        <div className="metric card">
          <span>Agent Runs</span>
          <strong>{analytics.agent_runs ?? '—'}</strong>
        </div>
        <div className="metric card">
          <span>Evaluation Runs</span>
          <strong>{analytics.evaluation_runs_count ?? '—'}</strong>
        </div>
      </div>

      <section className="card cardpad" style={{ marginBottom: 16 }}>
        <h2 style={{ margin: '0 0 12px' }}>
          <BarChart3 size={15} style={{ verticalAlign: 'middle', marginRight: 6 }} />
          Persisted Claim Verdict Distribution
        </h2>
        <div style={{ height: 240 }}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={Object.entries(analytics.claim_verdicts || {}).map(([name, value]) => ({ name, value }))}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e2d4a" vertical={false} />
              <XAxis dataKey="name" tick={{ fill: '#9aa9c1', fontSize: 10 }} />
              <YAxis tick={{ fill: '#9aa9c1', fontSize: 11 }} allowDecimals={false} />
              <Tooltip contentStyle={{ background: '#0d1526', border: '1px solid #1e2d4a' }} />
              <Bar dataKey="value" fill="#38bdf8" radius={[5, 5, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </section>

      <div className="grid two">
        <section className="card cardpad">
          <h2 style={{ margin: '0 0 10px' }}>
            <FlaskConical size={15} style={{ verticalAlign: 'middle', marginRight: 6 }} />
            Register Labeled Evaluation Dataset
          </h2>
          {canEval ? (
            <div className="formstack">
              <div className="grid two" style={{ marginBottom: 0 }}>
                <input value={dsName} onChange={(e) => setDsName(e.target.value)} placeholder="Dataset name" />
                <input value={dsVersion} onChange={(e) => setDsVersion(e.target.value)} placeholder="Version" />
              </div>
              <div className="grid two" style={{ marginBottom: 0 }}>
                <select value={dsSplit} onChange={(e) => setDsSplit(e.target.value)}>
                  <option value="test">test</option>
                  <option value="validation">validation</option>
                  <option value="train">train</option>
                </select>
                <input value={dsProv} onChange={(e) => setDsProv(e.target.value)} placeholder="Provenance" />
              </div>
              <div className="field">
                <label>Import JSON or CSV Dataset File (optional)</label>
                <input
                  type="file"
                  accept=".json,.csv"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) handleDatasetFile(f);
                  }}
                />
              </div>
              <textarea value={dsRecords} onChange={(e) => setDsRecords(e.target.value)} style={{ fontFamily: 'JetBrains Mono', minHeight: 110 }} />
              <button
                className="primary"
                onClick={() =>
                  onAction(async () => {
                    const res = await apiRequest('/evaluation/datasets', {
                      method: 'POST',
                      body: JSON.stringify({
                        name: dsName,
                        version: dsVersion,
                        split: dsSplit,
                        provenance: dsProv,
                        records: JSON.parse(dsRecords),
                      }),
                    });
                    setSelectedDs(res.id);
                    await onRefresh();
                  }, 'Evaluation dataset registered.')
                }
              >
                Save Dataset Version
              </button>
            </div>
          ) : (
            <div className="disclaimer">Role '{user.role}' cannot create evaluation datasets.</div>
          )}
        </section>

        <section className="card cardpad">
          <h2 style={{ margin: '0 0 10px' }}>Run Scientific Model Evaluation</h2>
          <div className="formstack">
            <select value={selectedDs} onChange={(e) => setSelectedDs(e.target.value)}>
              <option value="">Select registered dataset…</option>
              {evalDatasets.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name} ({d.split} v{d.version}, {d.sample_count} samples)
                </option>
              ))}
            </select>
            <div className="grid two" style={{ marginBottom: 0 }}>
              <input value={modelName} onChange={(e) => setModelName(e.target.value)} placeholder="Model identifier (or unconfigured)" />
              <input value={modelVersion} onChange={(e) => setModelVersion(e.target.value)} placeholder="Model version" />
            </div>
            <textarea
              value={predsJson}
              onChange={(e) => setPredsJson(e.target.value)}
              placeholder='Optional predictions JSON: [{"sample_id":"s1","predicted_label":0,"score":0.1}, ...]. Leave blank for honest null baseline.'
              style={{ fontFamily: 'JetBrains Mono', minHeight: 90 }}
            />
            <div className="pillrow">
              <button
                className="primary"
                disabled={!canEval || !selectedDs}
                onClick={() =>
                  onAction(async () => {
                    const predictions = predsJson.trim() ? JSON.parse(predsJson) : null;
                    const res = await apiRequest('/evaluation/run', {
                      method: 'POST',
                      body: JSON.stringify({ dataset_id: selectedDs, model_name: modelName, model_version: modelVersion || '1.0', predictions }),
                    });
                    setSelectedRun({
                      id: res.evaluation_run_id,
                      dataset_name: `${res.dataset_name} (${res.split} v${res.dataset_version})`,
                      model_name: res.model_name,
                      model_version: res.model_version,
                      sample_count: res.sample_count,
                      metrics: res,
                      confusion_matrix: res.confusion_matrix || {},
                      error_analysis: {
                        false_positives_count: res.false_positives_count || 0,
                        false_negatives_count: res.false_negatives_count || 0,
                        false_positives: res.false_positives || [],
                        false_negatives: res.false_negatives || [],
                      },
                    });
                    await onRefresh();
                  }, 'Evaluation run persisted.')
                }
              >
                Execute Evaluation
              </button>
              <button className="outline" onClick={() => onAction(async () => { await apiRequest('/evaluate', { method: 'POST' }); await onRefresh(); }, 'Fixture coverage recorded.')}>
                Run Fixture Coverage Check
              </button>
            </div>
          </div>
        </section>
      </div>

      <section className="card tablecard" style={{ marginTop: 16 }}>
        <div className="sectionhead">
          <div>
            <h2>Persisted Evaluation Runs ({evalRuns.length})</h2>
            <p>Click any run to inspect confusion matrix, per-class metrics, and FP/FN errors; check boxes to compare runs.</p>
          </div>
        </div>
        <table>
          <thead>
            <tr>
              <th>Compare</th>
              <th>Dataset</th>
              <th>Model</th>
              <th>Samples</th>
              <th>Precision / Recall / F1 / ROC-AUC / PR-AUC</th>
              <th>Leakage</th>
              <th>Limitation</th>
            </tr>
          </thead>
          <tbody>
            {evalRuns.map((r) => {
              const m = r.metrics?.metrics || r.metrics?.model_metrics || {};
              const leak = r.metrics?.leakage_check;
              return (
                <tr key={r.id} className="clickable" onClick={() => setSelectedRun(r)}>
                  <td onClick={(e) => e.stopPropagation()}>
                    <input
                      type="checkbox"
                      style={{ width: 'auto' }}
                      checked={compareIds.includes(r.id)}
                      onChange={(e) =>
                        setCompareIds((prev) => (e.target.checked ? [...prev, r.id] : prev.filter((x) => x !== r.id)))
                      }
                    />
                  </td>
                  <td>{r.dataset_name}</td>
                  <td>{r.model_name} ({r.model_version})</td>
                  <td>{r.sample_count}</td>
                  <td className="mono">
                    P={m.precision ?? 'unavailable'} · R={m.recall ?? 'unavailable'} · F1={m.f1 ?? 'unavailable'} · ROC={m.roc_auc ?? 'unavailable'} · PR={m.pr_auc ?? 'unavailable'}
                  </td>
                  <td>
                    {leak ? (
                      <span className={`tag ${leak.leakage_detected ? 'red' : 'green'}`}>
                        {leak.leakage_detected ? `LEAK (${leak.overlapping_samples})` : 'CLEAN'}
                      </span>
                    ) : (
                      '—'
                    )}
                  </td>
                  <td>{r.limitation}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>

      {comparedRuns.length >= 2 && (
        <section className="card cardpad" style={{ marginTop: 16 }}>
          <h2 style={{ margin: '0 0 10px' }}>Side-by-Side Model Comparison ({comparedRuns.length} runs)</h2>
          <div style={{ height: 220 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={comparedRuns.map((r) => {
                  const m = r.metrics?.metrics || {};
                  return {
                    name: `${r.model_name} (${r.model_version})`,
                    precision: m.precision ?? 0,
                    recall: m.recall ?? 0,
                    f1: m.f1 ?? 0,
                    roc_auc: m.roc_auc ?? 0,
                  };
                })}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#1e2d4a" vertical={false} />
                <XAxis dataKey="name" tick={{ fill: '#9aa9c1', fontSize: 11 }} />
                <YAxis domain={[0, 1]} tick={{ fill: '#9aa9c1', fontSize: 11 }} />
                <Tooltip contentStyle={{ background: '#0d1526', border: '1px solid #1e2d4a' }} />
                <Bar dataKey="precision" fill="#38bdf8" />
                <Bar dataKey="recall" fill="#10b981" />
                <Bar dataKey="f1" fill="#8b5cf6" />
                <Bar dataKey="roc_auc" fill="#f59e0b" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>
      )}

      {selectedRun && (
        <section className="card cardpad" style={{ marginTop: 16 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
            <h2 style={{ margin: 0 }}>
              Run Inspection: {selectedRun.model_name} ({selectedRun.model_version}) on {selectedRun.dataset_name}
            </h2>
            <button className="outline" onClick={() => setSelectedRun(null)}>Close</button>
          </div>
          <div className="grid two" style={{ marginBottom: 0 }}>
            <div>
              <b style={{ fontSize: 12 }}>Confusion Matrix (Labels: [0, 1])</b>
              {selectedRun.confusion_matrix?.matrix ? (
                <table style={{ marginTop: 6 }}>
                  <thead>
                    <tr>
                      <th>True \ Pred</th>
                      <th>Pred 0</th>
                      <th>Pred 1</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><b>True 0</b></td>
                      <td>TN = {selectedRun.confusion_matrix.matrix[0][0]}</td>
                      <td>FP = {selectedRun.confusion_matrix.matrix[0][1]}</td>
                    </tr>
                    <tr>
                      <td><b>True 1</b></td>
                      <td>FN = {selectedRun.confusion_matrix.matrix[1][0]}</td>
                      <td>TP = {selectedRun.confusion_matrix.matrix[1][1]}</td>
                    </tr>
                  </tbody>
                </table>
              ) : (
                <p className="muted">Confusion matrix unavailable (no predictions executed).</p>
              )}
              {selectedRun.metrics?.per_class && Object.keys(selectedRun.metrics.per_class).length > 0 && (
                <div style={{ marginTop: 10 }}>
                  <b style={{ fontSize: 12 }}>Per-Class Performance</b>
                  <pre style={{ fontSize: 11, background: 'var(--bg-root)', padding: 10, borderRadius: 8 }}>
                    {JSON.stringify(selectedRun.metrics.per_class, null, 2)}
                  </pre>
                </div>
              )}
            </div>
            <div>
              <b style={{ fontSize: 12 }}>
                False-Positive ({selectedRun.error_analysis?.false_positives_count ?? 0}) &amp; False-Negative ({selectedRun.error_analysis?.false_negatives_count ?? 0}) Analysis
              </b>
              <pre style={{ fontSize: 11, background: 'var(--bg-root)', padding: 10, borderRadius: 8, marginTop: 6, maxHeight: 240, overflow: 'auto' }}>
                {JSON.stringify(selectedRun.error_analysis || {}, null, 2)}
              </pre>
            </div>
          </div>
        </section>
      )}
    </>
  );
}

export function TeamManagementView({
  user,
  usersList,
  teams,
  auditLogs,
  onRefresh,
  onAction,
}: {
  user: UserProfile;
  usersList: AnyRecord[];
  teams: AnyRecord[];
  auditLogs: AnyRecord;
  onRefresh: () => Promise<void>;
  onAction: (fn: () => Promise<any>, message?: string) => Promise<any>;
}) {
  const [teamName, setTeamName] = useState('');
  const [teamDesc, setTeamDesc] = useState('');
  const [newEmail, setNewEmail] = useState('');
  const [newUsername, setNewUsername] = useState('');
  const [newFullName, setNewFullName] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [newRole, setNewRole] = useState('investigator');

  const canManageUsers = user.permissions.includes('users:manage');
  const canManageTeams = user.permissions.includes('teams:manage');

  return (
    <>
      <div className="pagehead">
        <div>
          <div className="eyebrow">ACCESS CONTROL &amp; TEAMS / 13</div>
          <h1>Team, User &amp; Audit Management</h1>
          <p>Role-based access control, team memberships, account activation, and tamper-evident security audit logs.</p>
        </div>
      </div>

      <div className="grid two">
        <section className="card cardpad">
          <h2 style={{ margin: '0 0 10px' }}>
            <Users size={15} style={{ verticalAlign: 'middle', marginRight: 6 }} />
            Teams ({teams.length})
          </h2>
          {canManageTeams && (
            <form
              className="formstack"
              style={{ marginBottom: 12 }}
              onSubmit={(e) => {
                e.preventDefault();
                onAction(async () => {
                  await apiRequest('/teams', { method: 'POST', body: JSON.stringify({ name: teamName, description: teamDesc }) });
                  setTeamName('');
                  setTeamDesc('');
                  await onRefresh();
                }, 'Team created.');
              }}
            >
              <input value={teamName} onChange={(e) => setTeamName(e.target.value)} placeholder="New team name" required minLength={2} />
              <input value={teamDesc} onChange={(e) => setTeamDesc(e.target.value)} placeholder="Team description" />
              <button className="primary" type="submit">
                Create Team
              </button>
            </form>
          )}
          {teams.map((t) => (
            <div className="evidenceitem" style={{ paddingLeft: 0, paddingRight: 0 }} key={t.id}>
              <b>{t.name}</b>
              <small>{t.description || t.id}</small>
              <div className="pillrow" style={{ marginTop: 6 }}>
                {(t.members || []).map((m: AnyRecord) => (
                  <span className="tag" key={m.user_id}>
                    {m.username} ({m.role_in_team})
                  </span>
                ))}
              </div>
            </div>
          ))}
        </section>

        <section className="card cardpad">
          <h2 style={{ margin: '0 0 10px' }}>
            <UserPlus size={15} style={{ verticalAlign: 'middle', marginRight: 6 }} />
            Create User Account
          </h2>
          {canManageUsers ? (
            <form
              className="formstack"
              onSubmit={(e) => {
                e.preventDefault();
                onAction(async () => {
                  await apiRequest('/users', {
                    method: 'POST',
                    body: JSON.stringify({
                      email: newEmail,
                      username: newUsername,
                      full_name: newFullName,
                      password: newPassword,
                      role: newRole,
                    }),
                  });
                  setNewEmail('');
                  setNewUsername('');
                  setNewFullName('');
                  setNewPassword('');
                  await onRefresh();
                }, 'User created.');
              }}
            >
              <input value={newFullName} onChange={(e) => setNewFullName(e.target.value)} placeholder="Full name" required />
              <input value={newUsername} onChange={(e) => setNewUsername(e.target.value)} placeholder="Username" required />
              <input value={newEmail} onChange={(e) => setNewEmail(e.target.value)} type="email" placeholder="Email" required />
              <input value={newPassword} onChange={(e) => setNewPassword(e.target.value)} type="password" placeholder="Password (8+ chars)" required minLength={8} />
              <select value={newRole} onChange={(e) => setNewRole(e.target.value)}>
                {['platform_admin', 'org_admin', 'investigator', 'analyst', 'researcher', 'viewer'].map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </select>
              <button className="primary" type="submit">
                Provision User
              </button>
            </form>
          ) : (
            <div className="disclaimer">User provisioning and role administration require Administrator privileges.</div>
          )}
        </section>
      </div>

      {canManageUsers && (
        <section className="card tablecard" style={{ marginBottom: 16 }}>
          <div className="sectionhead">
            <h2>Organization Users ({usersList.length})</h2>
          </div>
          <table>
            <thead>
              <tr>
                <th>User</th>
                <th>Role</th>
                <th>Status</th>
                <th>Last Login</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {usersList.map((u) => (
                <tr key={u.id}>
                  <td>
                    <b>{u.full_name}</b>
                    <small>
                      @{u.username} · {u.email}
                    </small>
                  </td>
                  <td>
                    <select
                      style={{ width: 'auto' }}
                      value={u.role}
                      onChange={(e) =>
                        onAction(async () => {
                          await apiRequest(`/users/${u.id}`, { method: 'PATCH', body: JSON.stringify({ role: e.target.value }) });
                          await onRefresh();
                        }, 'User role updated.')
                      }
                    >
                      {['platform_admin', 'org_admin', 'investigator', 'analyst', 'researcher', 'viewer'].map((r) => (
                        <option key={r} value={r}>
                          {r}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td>
                    <span className={`tag ${u.is_active ? 'green' : 'red'}`}>{u.is_active ? 'ACTIVE' : 'DEACTIVATED'}</span>
                  </td>
                  <td>{fmtDate(u.last_login_at)}</td>
                  <td>
                    {u.id !== user.id && (
                      <button
                        className="outline"
                        style={{ padding: '4px 9px', fontSize: 11 }}
                        onClick={() =>
                          onAction(async () => {
                            await apiRequest(`/users/${u.id}`, {
                              method: 'PATCH',
                              body: JSON.stringify({ is_active: !u.is_active }),
                            });
                            await onRefresh();
                          }, u.is_active ? 'Account deactivated.' : 'Account reactivated.')
                        }
                      >
                        {u.is_active ? 'Deactivate' : 'Activate'}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {user.permissions.includes('audit:read') && (
        <section className="card tablecard">
          <div className="sectionhead">
            <div>
              <h2>Security Audit Log ({auditLogs.total_records ?? 0})</h2>
              <p>Chained SHA-256 records of authentication, authorization, and ingestion events</p>
            </div>
            <span className={`tag ${auditLogs.chain_verified ? 'green' : 'red'}`}>
              {auditLogs.chain_verified ? 'HASH CHAIN VERIFIED' : 'CHAIN MISMATCH'}
            </span>
          </div>
          <table>
            <thead>
              <tr>
                <th>Time</th>
                <th>Action</th>
                <th>Actor</th>
                <th>Resource</th>
                <th>Status</th>
                <th>Record Hash</th>
              </tr>
            </thead>
            <tbody>
              {(auditLogs.logs || []).slice(0, 30).map((l: AnyRecord) => (
                <tr key={l.id}>
                  <td>{fmtDate(l.created_at)}</td>
                  <td>{l.action}</td>
                  <td className="mono">{l.actor_user_id || 'anonymous'}</td>
                  <td>
                    {l.resource_type}:{l.resource_id}
                  </td>
                  <td>
                    <span className={`tag ${l.status === 'SUCCESS' ? 'green' : 'red'}`}>{l.status}</span>
                  </td>
                  <td className="mono">{l.record_hash?.slice(0, 14)}…</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </>
  );
}

export function SettingsView({
  user,
  models,
  sysConfig,
  onAction,
  onUserUpdated,
}: {
  user: UserProfile;
  models: AnyRecord;
  sysConfig: AnyRecord;
  onAction: (fn: () => Promise<any>, message?: string) => Promise<any>;
  onUserUpdated: (u: UserProfile) => void;
}) {
  const [fullName, setFullName] = useState(user.full_name);
  const [curPass, setCurPass] = useState('');
  const [newPass, setNewPass] = useState('');

  const deps = models.dependencies || {};
  const catalog: AnyRecord[] = models.catalog || [];

  return (
    <>
      <div className="pagehead">
        <div>
          <div className="eyebrow">SYSTEM HEALTH &amp; PROFILE / 14</div>
          <h1>Settings, Model Health &amp; Security Controls</h1>
          <p>Account profile, runtime dependencies, AI model catalog availability, and operational safeguards.</p>
        </div>
      </div>

      <div className="grid two">
        <section className="card cardpad">
          <h2 style={{ margin: '0 0 10px' }}>My Profile &amp; Security</h2>
          <form
            className="formstack"
            onSubmit={(e) => {
              e.preventDefault();
              onAction(async () => {
                const updated = await apiRequest('/auth/me', {
                  method: 'PATCH',
                  body: JSON.stringify({
                    full_name: fullName,
                    current_password: newPass ? curPass : undefined,
                    new_password: newPass || undefined,
                  }),
                });
                onUserUpdated(updated);
                setCurPass('');
                setNewPass('');
              }, 'Profile updated.');
            }}
          >
            <div className="field">
              <label>Full Name</label>
              <input value={fullName} onChange={(e) => setFullName(e.target.value)} required />
            </div>
            <div className="field">
              <label>Current Password (only if changing password)</label>
              <input type="password" value={curPass} onChange={(e) => setCurPass(e.target.value)} />
            </div>
            <div className="field">
              <label>New Password (optional, 8+ chars)</label>
              <input type="password" value={newPass} onChange={(e) => setNewPass(e.target.value)} minLength={8} />
            </div>
            <button className="primary" type="submit">
              Save Profile
            </button>
          </form>
        </section>

        <section className="card cardpad">
          <h2 style={{ margin: '0 0 10px' }}>Runtime &amp; Dependency Health</h2>
          <div className="capability" style={{ paddingLeft: 0, paddingRight: 0 }}>
            <div>
              <b>Compute Device</b>
              <small>{deps.device?.torch_installed ? `PyTorch ${deps.device.torch_version}` : 'PyTorch not active / CPU fallback'}</small>
            </div>
            <span className="tag">{deps.device?.device || 'cpu'}</span>
          </div>
          <div className="capability" style={{ paddingLeft: 0, paddingRight: 0 }}>
            <div>
              <b>Media Binaries (FFmpeg / FFprobe)</b>
              <small>Required for video frame sampling &amp; non-WAV decoding</small>
            </div>
            <span className={`tag ${deps.ffmpeg ? 'green' : 'amber'}`}>
              ffmpeg={deps.ffmpeg ? 'yes' : 'no'} · ffprobe={deps.ffprobe ? 'yes' : 'no'}
            </span>
          </div>
          <div className="capability" style={{ paddingLeft: 0, paddingRight: 0 }}>
            <div>
              <b>Storage &amp; Database</b>
              <small>
                DB={sysConfig.database_dialect || 'sqlite'} · Storage={sysConfig.storage_backend || 'local'} · Retention=
                {sysConfig.retention_days || 365}d
              </small>
            </div>
            <span className="tag green">{sysConfig.env || 'dev'}</span>
          </div>
          <div className="capability" style={{ paddingLeft: 0, paddingRight: 0 }}>
            <div>
              <b>Rate Limit &amp; Upload Cap</b>
              <small>
                {sysConfig.rate_limit_per_minute || 600} req/min · Max upload {sysConfig.max_upload_mb || 50} MB
              </small>
            </div>
            <span className="tag green">ENFORCED</span>
          </div>
          {user.permissions.includes('system:admin') && (
            <div style={{ marginTop: 10 }}>
              <button
                className="outline"
                onClick={() =>
                  onAction(
                    () => apiRequest('/system/retention/prune', { method: 'POST' }),
                    'Retention cleanup executed for expired tokens & unlinked media.'
                  )
                }
              >
                Run Data Retention Cleanup
              </button>
            </div>
          )}
        </section>
      </div>

      <section className="card tablecard">
        <div className="sectionhead">
          <div>
            <h2>
              <ShieldCheck size={15} style={{ verticalAlign: 'middle', marginRight: 6 }} />
              AI Model &amp; Forensic Adapter Catalog
            </h2>
            <p>Every adapter reports real configuration status and explicit limitations</p>
          </div>
        </div>
        <table>
          <thead>
            <tr>
              <th>Adapter ID</th>
              <th>Domain</th>
              <th>Type</th>
              <th>Status</th>
              <th>Version / Weights</th>
              <th>Limitations</th>
            </tr>
          </thead>
          <tbody>
            {catalog.map((m) => (
              <tr key={m.id}>
                <td className="mono">{m.id}</td>
                <td>{m.domain}</td>
                <td>{m.kind}</td>
                <td>
                  <span className={`tag ${m.status === 'AVAILABLE' ? 'green' : 'amber'}`}>{m.status}</span>
                </td>
                <td className="mono">{m.model_version}</td>
                <td>{m.limitations}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  );
}
