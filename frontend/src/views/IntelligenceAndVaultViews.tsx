import { useMemo, useState } from 'react';
import { Database, Download, Eye, FileText, GitBranch, Globe, RefreshCw, Search, X } from 'lucide-react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { apiDownload, apiRequest, fmtDate } from '../api';
import { PropagationGraph } from '../components/PropagationGraph';
import type { AnyRecord, UserProfile } from '../types';

export function ClaimVerificationView({
  scenarios,
  onAction,
  onCreateClaimCase,
}: {
  scenarios: AnyRecord[];
  onAction: (fn: () => Promise<any>, message?: string) => Promise<any>;
  onCreateClaimCase: (claim: string) => Promise<void>;
}) {
  const [claimText, setClaimText] = useState(
    'A fabricated clip falsely claims the central bridge collapsed on 2026-12-01 with 500 people affected.'
  );
  const [scenarioId, setScenarioId] = useState('scenario_02');
  const [allowExternal, setAllowExternal] = useState(false);
  const [result, setResult] = useState<AnyRecord | null>(null);

  const f = result?.findings;
  const citations: AnyRecord[] = f?.citations || [];
  const supporting = citations.filter((c) => c.stance === 'supports');
  const contradicting = citations.filter((c) => c.stance === 'contradicts');

  return (
    <>
      <div className="pagehead">
        <div>
          <div className="eyebrow">CLAIM INTELLIGENCE / 06</div>
          <h1>Claim Verification Workbench</h1>
          <p>Atomic claim decomposition, entity/date/location extraction, supporting vs contradicting sources, and external search.</p>
        </div>
      </div>

      <section className="card cardpad" style={{ marginBottom: 16 }}>
        <form
          className="formstack"
          onSubmit={(e) => {
            e.preventDefault();
            onAction(async () => {
              setResult(
                await apiRequest('/claims/verify', {
                  method: 'POST',
                  body: JSON.stringify({
                    claim_text: claimText,
                    scenario_id: scenarioId || null,
                    allow_external: allowExternal,
                  }),
                })
              );
            }, 'Claim verification completed.');
          }}
        >
          <div className="field">
            <label>Statement / Claim to Verify</label>
            <textarea value={claimText} onChange={(e) => setClaimText(e.target.value)} required minLength={5} />
          </div>
          <div className="grid two" style={{ marginBottom: 0 }}>
            <div className="field">
              <label>Evidence Corpus Scope</label>
              <select value={scenarioId} onChange={(e) => setScenarioId(e.target.value)}>
                <option value="">All persisted evidence records</option>
                {scenarios.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.id} — {s.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="field" style={{ display: 'flex', alignItems: 'flex-end' }}>
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  style={{ width: 'auto' }}
                  checked={allowExternal}
                  onChange={(e) => setAllowExternal(e.target.checked)}
                />
                Query configured external search providers (when server enabled)
              </label>
            </div>
          </div>
          <div className="pillrow">
            <button className="primary" type="submit">
              <Search size={14} /> Verify Claim
            </button>
            <button className="outline" type="button" onClick={() => onCreateClaimCase(claimText)}>
              Launch Full Investigation &amp; Analyst Review
            </button>
          </div>
        </form>
      </section>

      {f && (
        <div className="grid two">
          <section className="card cardpad">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
              <h2 style={{ margin: 0 }}>Verdict: {f.verdict}</h2>
              <span className="tag">{f.supporting_evidence} supports · {f.contradicting_evidence} contradicts</span>
            </div>
            <h3 style={{ fontSize: 13, margin: '10px 0 6px' }}>Decomposed Sub-Claims</h3>
            {f.sub_claim_assessments?.map((sc: AnyRecord, idx: number) => (
              <div className="evidenceitem" style={{ paddingLeft: 0, paddingRight: 0 }} key={idx}>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                  <span>{sc.claim_text}</span>
                  <span className="tag">{sc.verdict}</span>
                </div>
              </div>
            ))}
            <h3 style={{ fontSize: 13, margin: '14px 0 6px' }}>Extracted Entities &amp; Context</h3>
            <pre style={{ fontSize: 11, background: 'var(--bg-root)', padding: 10, borderRadius: 8 }}>
              {JSON.stringify(f.extracted_entities, null, 2)}
            </pre>
          </section>

          <section className="card cardpad">
            <h2 style={{ margin: '0 0 10px' }}>
              Supporting ({supporting.length}) &amp; Contradicting ({contradicting.length}) Sources
            </h2>
            {citations.length ? (
              citations.map((c: AnyRecord) => (
                <div className="evidenceitem" style={{ paddingLeft: 0, paddingRight: 0 }} key={c.evidence_id}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                    <b>{c.source_id}</b>
                    <span className={`tag ${c.stance === 'supports' ? 'green' : c.stance === 'contradicts' ? 'red' : 'amber'}`}>
                      {c.stance} ({c.relevance})
                    </span>
                  </div>
                  <small>
                    Tier: {c.source_tier} · {c.credibility_note}
                  </small>
                  {c.source_url && (
                    <div>
                      <a href={c.source_url} target="_blank" rel="noreferrer" style={{ color: 'var(--accent)', fontSize: 11 }}>
                        {c.source_url}
                      </a>
                    </div>
                  )}
                  <p>{c.excerpt}</p>
                </div>
              ))
            ) : (
              <p className="muted">No matching local evidence citations found.</p>
            )}
            {f.external_results?.length > 0 && (
              <div style={{ marginTop: 12 }}>
                <h3 style={{ fontSize: 13 }}>External Search Results</h3>
                {f.external_results.map((ext: AnyRecord, i: number) => (
                  <div className="evidenceitem" style={{ paddingLeft: 0, paddingRight: 0 }} key={i}>
                    <b>
                      <Globe size={12} /> {ext.provider} · {ext.source_id}
                    </b>
                    {ext.source_url && (
                      <a href={ext.source_url} target="_blank" rel="noreferrer" style={{ color: 'var(--accent)', fontSize: 11 }}>
                        {ext.source_url}
                      </a>
                    )}
                    <p>{ext.excerpt}</p>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      )}
    </>
  );
}

export function SocialIntelligenceView({
  scenarios,
  scenario,
  setScenario,
  graph,
  onLoadGraph,
  onAction,
}: {
  scenarios: AnyRecord[];
  scenario: string;
  setScenario: (s: string) => void;
  graph: AnyRecord;
  onLoadGraph: (s?: string) => Promise<any>;
  onAction: (fn: () => Promise<any>, message?: string) => Promise<any>;
}) {
  const [customJson, setCustomJson] = useState(
    JSON.stringify(
      [
        { id: 'ext_1', account_id: 'org_official', caption: 'Initial advisory', created_at: '2026-12-12T10:00:00Z' },
        { id: 'ext_2', account_id: 'acct_alpha', parent_post_id: 'ext_1', created_at: '2026-12-12T10:00:20Z' },
        { id: 'ext_3', account_id: 'acct_beta', parent_post_id: 'ext_2', created_at: '2026-12-12T10:00:40Z' },
      ],
      null,
      2
    )
  );
  const [customName, setCustomName] = useState('Authorized Dataset Import');
  const [activeGraph, setActiveGraph] = useState<AnyRecord | null>(null);

  const shown = activeGraph || graph;
  const metrics = shown.metrics || shown.analysis?.findings || {};

  return (
    <>
      <div className="pagehead">
        <div>
          <div className="eyebrow">SOCIAL PROPAGATION / 07</div>
          <h1>Social Propagation Intelligence</h1>
          <p>Interactive propagation graph, community clusters, influential nodes, timeline, and observed vs inferred distinction.</p>
        </div>
        <div className="headactions">
          <select
            style={{ width: 'auto' }}
            value={scenario}
            onChange={(e) => {
              setActiveGraph(null);
              setScenario(e.target.value);
              onLoadGraph(e.target.value);
            }}
          >
            {scenarios.map((s) => (
              <option key={s.id} value={s.id}>
                {s.id} · {s.name}
              </option>
            ))}
          </select>
          <button
            className="outline"
            onClick={() => {
              setActiveGraph(null);
              onLoadGraph(scenario);
            }}
          >
            <RefreshCw size={14} /> Rebuild Graph
          </button>
        </div>
      </div>

      <div className="metricgrid">
        <div className="metric card">
          <span>Observed Posts / Edges</span>
          <strong>{metrics.posts ?? metrics.post_count ?? '—'}</strong>
          <small>{metrics.repost_edges ?? 0} repost edges · depth {metrics.max_cascade_depth ?? 0}</small>
        </div>
        <div className="metric card">
          <span>Observed Accounts</span>
          <strong>{metrics.accounts ?? metrics.unique_accounts ?? '—'}</strong>
          <small>Inferred communities: {metrics.community_count ?? 0}</small>
        </div>
        <div className="metric card">
          <span>Inferred Coordination Risk</span>
          <strong style={{ fontSize: 15 }}>{metrics.coordination_risk || '—'}</strong>
          <small>Burst z-score: {metrics.burst_z_score ?? 0}</small>
        </div>
        <div className="metric card">
          <span>Cross-Community Bridges</span>
          <strong>{metrics.cross_community_edges ?? '—'}</strong>
          <small>Graph density: {metrics.graph_density ?? 0}</small>
        </div>
      </div>

      <div className="card" style={{ marginBottom: 16 }}>
        <div className="sectionhead">
          <div>
            <h2>
              <GitBranch size={15} style={{ verticalAlign: 'middle', marginRight: 6 }} />
              {activeGraph ? `Custom Dataset: ${activeGraph.name}` : `SimuSocial Scenario ${scenario} (SYNTHETIC)`}
            </h2>
            <p>
              <b>Observed:</b> post/repost edges &amp; timestamps · <b>Inferred:</b> modularity communities, centrality &amp; burst risk.
            </p>
          </div>
          <span className="tag purple">{shown.is_synthetic !== false ? 'SYNTHETIC' : 'AUTHORIZED DATA'}</span>
        </div>
        <PropagationGraph data={shown} />
      </div>

      <div className="grid two">
        <section className="card cardpad">
          <h2 style={{ margin: '0 0 10px' }}>Propagation Timeline &amp; Influential Nodes</h2>
          {metrics.temporal_buckets?.length > 0 && (
            <div style={{ height: 180, marginBottom: 12 }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={metrics.temporal_buckets}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e2d4a" vertical={false} />
                  <XAxis dataKey="bucket" tick={{ fill: '#9aa9c1', fontSize: 11 }} />
                  <YAxis tick={{ fill: '#9aa9c1', fontSize: 11 }} allowDecimals={false} />
                  <Tooltip contentStyle={{ background: '#0d1526', border: '1px solid #1e2d4a' }} />
                  <Bar dataKey="events" fill="#38bdf8" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
          {metrics.top_influential_nodes?.length > 0 && (
            <table>
              <thead>
                <tr>
                  <th>Node (Inferred Centrality)</th>
                  <th>Kind</th>
                  <th>PageRank</th>
                  <th>Betweenness</th>
                </tr>
              </thead>
              <tbody>
                {metrics.top_influential_nodes.slice(0, 6).map((n: AnyRecord) => (
                  <tr key={n.node_id}>
                    <td className="mono">{n.node_id}</td>
                    <td>{n.kind}</td>
                    <td>{n.pagerank}</td>
                    <td>{n.betweenness_centrality}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {metrics.community_clusters?.length > 0 && (
            <div style={{ marginTop: 12 }}>
              <b style={{ fontSize: 12 }}>Detected Community Clusters (Inferred)</b>
              <div className="pillrow" style={{ marginTop: 6 }}>
                {metrics.community_clusters.map((cl: AnyRecord) => (
                  <span className="tag" key={cl.cluster_id}>
                    Cluster #{cl.cluster_id}: {cl.size} nodes
                  </span>
                ))}
              </div>
            </div>
          )}
          <div className="disclaimer" style={{ margin: '12px 0 0' }}>
            High posting frequency or centrality does not prove bot or malicious activity. Alternative explanations:{' '}
            {(metrics.alternative_explanations || []).join(' ')}
          </div>
        </section>

        <section className="card cardpad">
          <h2 style={{ margin: '0 0 10px' }}>Analyze Authorized External Dataset (JSON)</h2>
          <div className="formstack">
            <input value={customName} onChange={(e) => setCustomName(e.target.value)} placeholder="Dataset name" />
            <textarea value={customJson} onChange={(e) => setCustomJson(e.target.value)} style={{ minHeight: 160, fontFamily: 'JetBrains Mono' }} />
            <button
              className="primary"
              onClick={() =>
                onAction(async () => {
                  const posts = JSON.parse(customJson);
                  const res = await apiRequest('/propagation/analyze', {
                    method: 'POST',
                    body: JSON.stringify({ name: customName, source_type: 'authorized_export', is_synthetic: false, posts }),
                  });
                  setActiveGraph({ ...res, metrics: res.analysis.findings });
                }, 'Custom propagation graph analyzed.')
              }
            >
              Analyze Custom Graph
            </button>
          </div>
        </section>
      </div>
    </>
  );
}

export function EvidenceVaultView({
  evidence,
  cases,
  onAction,
  onOpenCase,
}: {
  evidence: AnyRecord[];
  cases: AnyRecord[];
  onAction: (fn: () => Promise<any>, message?: string) => Promise<any>;
  onOpenCase: (id: string) => Promise<void>;
}) {
  const [query, setQuery] = useState('');
  const [invFilter, setInvFilter] = useState('');
  const [agentFilter, setAgentFilter] = useState('');
  const [results, setResults] = useState<AnyRecord[] | null>(null);
  const [inspected, setInspected] = useState<AnyRecord | null>(null);

  const list = useMemo(() => {
    const base = results ?? evidence;
    return base.filter((e) => {
      if (invFilter && e.investigation_id !== invFilter) return false;
      if (agentFilter && e.agent_name !== agentFilter) return false;
      return true;
    });
  }, [results, evidence, invFilter, agentFilter]);

  const agentsList = useMemo(() => Array.from(new Set(evidence.map((e) => e.agent_name).filter(Boolean))), [evidence]);

  const openCustodyPreview = (ev: AnyRecord) => {
    setInspected({ evidence: ev, loading: true });
    onAction(async () => {
      const cust = await apiRequest(`/evidence/${ev.id}/export`);
      setInspected(cust);
    });
  };

  return (
    <>
      <div className="pagehead">
        <div>
          <div className="eyebrow">EVIDENCE VAULT / 09</div>
          <h1>Evidence Vault &amp; Custody Ledger</h1>
          <p>FTS5-indexed evidence records with lineage preview, SHA-256 hashes, chain hashes, and custody exports.</p>
        </div>
      </div>

      <div className="toolbar">
        <div className="search">
          <Search size={15} />
          <input
            placeholder="Full-text search across observations, source IDs, agents…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                onAction(async () => {
                  setResults(await apiRequest(`/evidence?q=${encodeURIComponent(query)}`));
                });
              }
            }}
          />
        </div>
        <div className="pillrow">
          <select style={{ width: 'auto' }} value={invFilter} onChange={(e) => setInvFilter(e.target.value)}>
            <option value="">All investigations</option>
            {cases.map((c) => (
              <option key={c.id} value={c.id}>
                {c.id} · {c.title.slice(0, 28)}
              </option>
            ))}
          </select>
          <select style={{ width: 'auto' }} value={agentFilter} onChange={(e) => setAgentFilter(e.target.value)}>
            <option value="">All agents</option>
            {agentsList.map((ag) => (
              <option key={ag} value={ag}>
                {ag}
              </option>
            ))}
          </select>
          <button
            className="primary"
            onClick={() =>
              onAction(async () => {
                setResults(await apiRequest(`/evidence?q=${encodeURIComponent(query)}`));
              })
            }
          >
            Search Vault
          </button>
          {(results || invFilter || agentFilter) && (
            <button
              className="outline"
              onClick={() => {
                setQuery('');
                setInvFilter('');
                setAgentFilter('');
                setResults(null);
              }}
            >
              Reset
            </button>
          )}
        </div>
      </div>

      <div className="card tablecard">
        <table>
          <thead>
            <tr>
              <th>Evidence ID</th>
              <th>Investigation</th>
              <th>Agent / Source</th>
              <th>Observation</th>
              <th>SHA-256 Hash</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {list.map((e) => (
              <tr key={e.id}>
                <td className="mono">{e.id}</td>
                <td>
                  <button className="textbtn mono" onClick={() => e.investigation_id !== 'seed_reference' && onOpenCase(e.investigation_id)}>
                    {e.investigation_id}
                  </button>
                </td>
                <td>
                  <b>{e.agent_name}</b>
                  <small>{e.source_id}</small>
                </td>
                <td style={{ maxWidth: 340, overflowWrap: 'anywhere' }}>{e.observation.slice(0, 200)}</td>
                <td className="mono" style={{ fontSize: 10 }}>
                  {e.evidence_hash?.slice(0, 16)}…
                </td>
                <td>
                  <div className="pillrow">
                    <button className="outline" style={{ padding: '4px 8px', fontSize: 11 }} onClick={() => openCustodyPreview(e)}>
                      <Eye size={12} /> Inspect
                    </button>
                    <button
                      className="outline"
                      style={{ padding: '4px 8px', fontSize: 11 }}
                      onClick={() => onAction(() => apiDownload(`/evidence/${e.id}/export`, `${e.id}_custody.json`))}
                    >
                      <Download size={12} /> Custody
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!list.length && (
          <div className="empty">
            <Database size={24} />
            <p>No evidence records found.</p>
          </div>
        )}
      </div>

      {inspected && (
        <div className="modalbackdrop" role="dialog" aria-modal="true" aria-label="Evidence Custody Preview">
          <div className="modal">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
              <h2 style={{ margin: 0, fontFamily: 'Space Grotesk' }}>Evidence Custody &amp; Lineage: {inspected.evidence?.id}</h2>
              <button className="iconbtn" onClick={() => setInspected(null)}>
                <X size={16} />
              </button>
            </div>
            <div className="evidenceitem" style={{ paddingLeft: 0, paddingRight: 0 }}>
              <b>Source &amp; Timestamp</b>
              <small>
                {inspected.evidence?.agent_name} · {inspected.evidence?.source_id} · Collected: {fmtDate(inspected.evidence?.collection_timestamp || inspected.evidence?.created_at)}
              </small>
              <p>{inspected.evidence?.observation}</p>
            </div>
            {inspected.integrity_check && (
              <div className="evidenceitem" style={{ paddingLeft: 0, paddingRight: 0 }}>
                <b>Chain-of-Custody Integrity</b>
                <small className="mono">SHA-256: {inspected.integrity_check.stored_sha256}</small>
                <small className="mono">Prev Hash: {inspected.integrity_check.prev_hash || 'GENESIS'}</small>
                <small className="mono">Chain Hash: {inspected.integrity_check.chain_hash || 'N/A'}</small>
                <span className={`tag ${inspected.integrity_check.hash_matches ? 'green' : 'red'}`} style={{ marginTop: 6 }}>
                  {inspected.integrity_check.hash_matches ? 'HASH VERIFIED' : 'HASH MISMATCH'}
                </span>
              </div>
            )}
            <div className="evidenceitem" style={{ paddingLeft: 0, paddingRight: 0 }}>
              <b>Parent &amp; Derived Evidence Lineage</b>
              <small>Parent: {inspected.parent_evidence ? inspected.parent_evidence.id : 'None (root observation)'}</small>
              <small>Derived records: {(inspected.derived_evidence || []).length}</small>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

export function ReportsView({
  user,
  reports,
  cases,
  onAction,
  onOpenCase,
}: {
  user: UserProfile;
  reports: AnyRecord[];
  cases: AnyRecord[];
  onAction: (fn: () => Promise<any>, message?: string) => Promise<any>;
  onOpenCase: (id: string) => Promise<void>;
}) {
  const [preview, setPreview] = useState<AnyRecord | null>(null);
  const [genInvId, setGenInvId] = useState(cases[0]?.id || '');

  const canWrite = user.permissions.includes('investigations:write');

  return (
    <>
      <div className="pagehead">
        <div>
          <div className="eyebrow">REPORTING ENGINE / 10</div>
          <h1>Investigation Reports &amp; Exports</h1>
          <p>Versioned, HMAC-signed reports generated from persisted investigation records.</p>
        </div>
        {canWrite && cases.length > 0 && (
          <div className="headactions">
            <select style={{ width: 'auto', minWidth: 220 }} value={genInvId} onChange={(e) => setGenInvId(e.target.value)}>
              <option value="">Select case to snapshot…</option>
              {cases.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.id} · {c.title.slice(0, 32)}
                </option>
              ))}
            </select>
            <button
              className="primary"
              disabled={!genInvId}
              onClick={() =>
                onAction(async () => {
                  await apiRequest(`/investigations/${genInvId}/reports`, {
                    method: 'POST',
                    body: JSON.stringify({ reason: 'Snapshot generated from Reports Console' }),
                  });
                }, 'New report version generated.')
              }
            >
              Generate Report Version
            </button>
          </div>
        )}
      </div>

      <div className="card tablecard">
        <table>
          <thead>
            <tr>
              <th>Case</th>
              <th>Version</th>
              <th>Reason</th>
              <th>Verdict / Recommendation</th>
              <th>HMAC Integrity</th>
              <th>Preview &amp; Export</th>
            </tr>
          </thead>
          <tbody>
            {reports.map((r) => (
              <tr key={r.id}>
                <td>
                  <b style={{ cursor: 'pointer', color: 'var(--accent)' }} onClick={() => onOpenCase(r.investigation_id)}>
                    {r.investigation_title || r.investigation_id}
                  </b>
                  <small className="mono">{r.investigation_id}</small>
                </td>
                <td>v{r.version}</td>
                <td>
                  {r.change_reason}
                  <small>{fmtDate(r.created_at)}</small>
                </td>
                <td>
                  <span className="tag">{r.claim_verdict}</span>
                  <small>{r.recommendation}</small>
                </td>
                <td>
                  <span className={`tag ${r.signature_verified ? 'green' : 'amber'}`}>
                    {r.signature_verified ? 'HMAC VERIFIED' : 'UNSIGNED'}
                  </span>
                </td>
                <td>
                  <div className="pillrow">
                    <button
                      className="outline"
                      style={{ padding: '4px 8px', fontSize: 11 }}
                      onClick={() =>
                        onAction(async () => {
                          setPreview(await apiRequest(`/investigations/${r.investigation_id}/reports/${r.version}`));
                        })
                      }
                    >
                      <Eye size={12} /> Preview
                    </button>
                    {(['pdf', 'docx', 'json', 'csv'] as const).map((fmt) => (
                      <button
                        key={fmt}
                        className="outline"
                        style={{ padding: '4px 8px', fontSize: 11 }}
                        onClick={() =>
                          onAction(() =>
                            apiDownload(
                              `/investigations/${r.investigation_id}/reports/${r.version}/export?format=${fmt}`,
                              `${r.investigation_id}_v${r.version}.${fmt}`
                            )
                          )
                        }
                      >
                        <Download size={12} /> {fmt.toUpperCase()}
                      </button>
                    ))}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!reports.length && (
          <div className="empty">
            <FileText size={24} />
            <p>No reports generated yet. Run an investigation first.</p>
          </div>
        )}
      </div>

      {preview && (
        <div className="modalbackdrop" role="dialog" aria-modal="true" aria-label="Report Preview">
          <div className="modal" style={{ width: 'min(820px, 100%)' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
              <div>
                <div className="eyebrow">REPORT PREVIEW · v{preview.metadata?.report_version}</div>
                <h2 style={{ margin: 0, fontFamily: 'Space Grotesk' }}>{preview.metadata?.title}</h2>
              </div>
              <button className="iconbtn" onClick={() => setPreview(null)}>
                <X size={16} />
              </button>
            </div>
            <div className="evidenceitem" style={{ paddingLeft: 0, paddingRight: 0 }}>
              <b>Overview &amp; Integrity</b>
              <small className="mono">
                SHA-256: {preview.metadata?.report_sha256} · HMAC Verified: {String(preview.metadata?.signature_verified)}
              </small>
              <p>{preview.overview?.summary}</p>
            </div>
            {preview.conflicting_findings?.length > 0 && (
              <div className="disclaimer" style={{ margin: '10px 0' }}>
                <b>Conflicting Findings Preserved ({preview.conflicting_findings.length}):</b>{' '}
                {preview.conflicting_findings.map((c: AnyRecord) => c.summary).join(' | ')}
              </div>
            )}
            <div className="evidenceitem" style={{ paddingLeft: 0, paddingRight: 0 }}>
              <b>Agent Executions ({preview.agent_executions?.length || 0})</b>
              {(preview.agent_executions || []).map((ag: AnyRecord) => (
                <div key={ag.id} className="muted" style={{ marginTop: 4 }}>
                  • <b>{ag.agent_name}</b> [{ag.status}] — {ag.uncertainty}
                </div>
              ))}
            </div>
            <div className="evidenceitem" style={{ paddingLeft: 0, paddingRight: 0 }}>
              <b>Recommended Next Steps</b>
              {(preview.recommended_next_steps || []).map((s: string, i: number) => (
                <div key={i} className="muted">• {s}</div>
              ))}
            </div>
            <div className="footnote" style={{ margin: '10px 0 0' }}>
              <b>Methodology &amp; Limitations:</b> {(preview.methodology_and_limitations || []).join(' ')}
            </div>
          </div>
        </div>
      )}
    </>
  );
}
