import { useMemo, useState } from 'react';
import type { AnyRecord } from '../types';

export function PropagationGraph({ data }: { data: AnyRecord }) {
  const nodes: AnyRecord[] = data.nodes || [];
  const edges: AnyRecord[] = data.edges || [];
  const [selected, setSelected] = useState<AnyRecord | null>(null);
  const [zoom, setZoom] = useState(1);
  const [filterKind, setFilterKind] = useState<'all' | 'account' | 'post'>('all');
  const [layout, setLayout] = useState<'radial' | 'cascade'>('radial');

  const width = 880;
  const height = 430;

  const { visibleNodes, pos, accounts, posts } = useMemo(() => {
    const accs = nodes.filter((n) => n.kind === 'account');
    const psts = nodes.filter((n) => n.kind === 'post');
    const pMap: Record<string, { x: number; y: number }> = {};

    if (layout === 'radial') {
      accs.forEach((n, i) => {
        const a = (2 * Math.PI * i) / Math.max(1, accs.length);
        pMap[n.id] = { x: width / 2 + Math.cos(a) * 330, y: height / 2 + Math.sin(a) * 165 };
      });
      psts.forEach((n, i) => {
        const a = (2 * Math.PI * i) / Math.max(1, psts.length);
        pMap[n.id] = { x: width / 2 + Math.cos(a) * 195, y: height / 2 + Math.sin(a) * 100 };
      });
    } else {
      accs.forEach((n, i) => {
        pMap[n.id] = {
          x: 60 + ((i + 0.5) / Math.max(1, accs.length)) * (width - 120),
          y: 75 + (i % 2) * 36,
        };
      });
      psts.forEach((n, i) => {
        pMap[n.id] = {
          x: 60 + ((i + 0.5) / Math.max(1, psts.length)) * (width - 120),
          y: 230 + (i % 4) * 42,
        };
      });
    }

    const vis = filterKind === 'all' ? nodes : nodes.filter((n) => n.kind === filterKind);
    return { visibleNodes: vis, pos: pMap, accounts: accs, posts: psts };
  }, [nodes, filterKind, layout]);

  const neighborSet = useMemo(() => {
    if (!selected) return new Set<string>();
    const s = new Set<string>([selected.id]);
    edges.forEach((e) => {
      if (e.source === selected.id) s.add(e.target);
      if (e.target === selected.id) s.add(e.source);
    });
    return s;
  }, [selected, edges]);

  const vbW = width / zoom;
  const vbH = height / zoom;
  const vbX = (width - vbW) / 2;
  const vbY = (height - vbH) / 2;

  return (
    <div>
      <div className="toolbar" style={{ padding: '0 18px', marginBottom: 4 }}>
        <div className="pillrow">
          <button className={`outline ${layout === 'radial' ? 'active' : ''}`} style={{ padding: '4px 10px', fontSize: 11 }} onClick={() => setLayout('radial')}>
            Radial Ring
          </button>
          <button className={`outline ${layout === 'cascade' ? 'active' : ''}`} style={{ padding: '4px 10px', fontSize: 11 }} onClick={() => setLayout('cascade')}>
            Cascade Tiers
          </button>
          <select style={{ width: 'auto', padding: '4px 8px', fontSize: 11 }} value={filterKind} onChange={(e) => setFilterKind(e.target.value as any)}>
            <option value="all">All Nodes ({nodes.length})</option>
            <option value="account">Accounts Only ({accounts.length})</option>
            <option value="post">Posts Only ({posts.length})</option>
          </select>
        </div>
        <div className="pillrow">
          <button className="outline" style={{ padding: '4px 9px', fontSize: 11 }} onClick={() => setZoom((z) => Math.max(0.7, Number((z - 0.2).toFixed(1))))}>
            −
          </button>
          <span className="muted" style={{ alignSelf: 'center' }}>{Math.round(zoom * 100)}%</span>
          <button className="outline" style={{ padding: '4px 9px', fontSize: 11 }} onClick={() => setZoom((z) => Math.min(2.4, Number((z + 0.2).toFixed(1))))}>
            +
          </button>
          {zoom !== 1 && (
            <button className="outline" style={{ padding: '4px 9px', fontSize: 11 }} onClick={() => setZoom(1)}>
              Reset
            </button>
          )}
        </div>
      </div>

      <div className="graphwrap">
        <svg viewBox={`${vbX} ${vbY} ${vbW} ${vbH}`} role="img" aria-label="Propagation network graph">
          {edges.map((e, i) => {
            if (!pos[e.source] || !pos[e.target]) return null;
            const highlighted = !selected || (neighborSet.has(e.source) && neighborSet.has(e.target));
            return (
              <line
                key={i}
                x1={pos[e.source].x}
                y1={pos[e.source].y}
                x2={pos[e.target].x}
                y2={pos[e.target].y}
                stroke={e.kind === 'repost' ? '#38bdf8' : '#2b4068'}
                strokeWidth={e.kind === 'repost' ? 1.6 : 1}
                opacity={highlighted ? (e.kind === 'repost' ? 0.85 : 0.45) : 0.08}
              />
            );
          })}
          {visibleNodes.map((n) => {
            const p = pos[n.id];
            if (!p) return null;
            const isSel = selected?.id === n.id;
            const inHood = !selected || neighborSet.has(n.id);
            return (
              <g
                key={n.id}
                transform={`translate(${p.x},${p.y})`}
                style={{ cursor: 'pointer' }}
                opacity={inHood ? 1 : 0.2}
                onClick={() => setSelected(isSel ? null : n)}
              >
                <circle
                  r={isSel ? 9.5 : n.kind === 'account' ? 6.5 : 4.5}
                  fill={n.kind === 'account' ? '#38bdf8' : '#f59e0b'}
                  stroke={isSel ? '#ffffff' : '#060913'}
                  strokeWidth={isSel ? 2 : 1.5}
                >
                  <title>
                    {n.label} ({n.kind})
                  </title>
                </circle>
              </g>
            );
          })}
        </svg>
      </div>
      <div style={{ display: 'flex', justifyContent: 'space-between', padding: '0 18px 14px', flexWrap: 'wrap', gap: 8 }}>
        <div className="pillrow muted">
          <span>
            <span className="dot" style={{ background: '#38bdf8', marginRight: 5 }} /> Account ({accounts.length})
          </span>
          <span>
            <span className="dot" style={{ background: '#f59e0b', marginRight: 5 }} /> Post ({posts.length})
          </span>
          <span>Cyan edge = Repost cascade · Slate edge = Published</span>
        </div>
        {selected && (
          <div className="tag">
            Selected {selected.kind}: {selected.label} ({selected.id}) · {Math.max(0, neighborSet.size - 1)} direct links
          </div>
        )}
      </div>
    </div>
  );
}
