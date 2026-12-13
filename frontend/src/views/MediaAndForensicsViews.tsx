import { useRef, useState } from 'react';
import { AudioLines, ChevronLeft, ChevronRight, Film, Globe, ShieldCheck, Trash2, Upload } from 'lucide-react';
import { API_ROOT, apiRequest, authenticatedMediaUrl, fmtDate, getStoredTokens } from '../api';
import { AudioCanvas } from '../components/AudioCanvas';
import type { AnyRecord, NavPage, UserProfile } from '../types';

interface Props {
  user: UserProfile;
  mediaList: AnyRecord[];
  onRefresh: () => Promise<void>;
  onAction: (fn: () => Promise<any>, message?: string) => Promise<any>;
  onCreateFromMedia: (mediaId: string, filename: string) => Promise<void>;
  onNavigate: (page: NavPage) => void;
}

export function MediaAnalysisView({ user, mediaList, onRefresh, onAction, onCreateFromMedia }: Props) {
  const [urlInput, setUrlInput] = useState('');
  const [urlHint, setUrlHint] = useState('');
  const canUpload = user.permissions.includes('media:upload');

  const handleFileUpload = async (file: File) => {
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
      await onRefresh();
      return data;
    }, `Uploaded & verified ${file.name} via magic-byte inspection.`);
  };

  return (
    <>
      <div className="pagehead">
        <div>
          <div className="eyebrow">MEDIA INGESTION / 03</div>
          <h1>Media Analysis &amp; Ingestion</h1>
          <p>
            Upload images (JPEG, PNG, WebP, TIFF), video (MP4, MOV, WebM, MKV), or audio (WAV, MP3, M4A, AAC, FLAC), or
            ingest via SSRF-guarded URL.
          </p>
        </div>
      </div>

      <div className="grid two">
        <section className="card cardpad">
          <h2 style={{ margin: '0 0 8px' }}>
            <Upload size={16} style={{ verticalAlign: 'middle', marginRight: 6 }} />
            Secure File Upload
          </h2>
          <p className="muted">Max 50 MB · Magic-byte verification · Decompression bomb guard · SHA-256 deduplication</p>
          {canUpload ? (
            <input
              type="file"
              accept="image/*,video/*,audio/*"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) handleFileUpload(f);
              }}
            />
          ) : (
            <div className="disclaimer">Your role ({user.role}) does not have media upload permission.</div>
          )}
          <div className="footnote" style={{ margin: '12px 0 0' }}>
            Uploaded media is stored as untrusted binary data and is never executed.
          </div>
        </section>

        <section className="card cardpad">
          <h2 style={{ margin: '0 0 8px' }}>
            <Globe size={16} style={{ verticalAlign: 'middle', marginRight: 6 }} />
            Controlled URL Ingestion (SSRF-Guarded)
          </h2>
          <p className="muted">Blocks loopback, RFC1918 private networks, cloud metadata IPs, and unsafe schemes.</p>
          <form
            className="formstack"
            onSubmit={(e) => {
              e.preventDefault();
              onAction(async () => {
                await apiRequest('/media/fetch-url', {
                  method: 'POST',
                  body: JSON.stringify({ url: urlInput, filename_hint: urlHint || undefined }),
                });
                setUrlInput('');
                setUrlHint('');
                await onRefresh();
              }, 'Remote media safely fetched and stored.');
            }}
          >
            <input
              value={urlInput}
              onChange={(e) => setUrlInput(e.target.value)}
              placeholder="https://example.org/sample.jpg"
              required
              disabled={!canUpload}
            />
            <input
              value={urlHint}
              onChange={(e) => setUrlHint(e.target.value)}
              placeholder="Optional filename hint (e.g. clip.mp4)"
              disabled={!canUpload}
            />
            <button className="primary" type="submit" disabled={!canUpload}>
              Fetch &amp; Validate Media
            </button>
          </form>
        </section>
      </div>

      <section className="card tablecard">
        <div className="sectionhead">
          <h2>Stored Media Repository ({mediaList.length})</h2>
        </div>
        <table>
          <thead>
            <tr>
              <th>Preview / File</th>
              <th>Kind &amp; MIME</th>
              <th>Size</th>
              <th>SHA-256</th>
              <th>Ingested</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {mediaList.map((m) => (
              <tr key={m.id}>
                <td>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    {m.has_thumbnail && (
                      <img
                        src={authenticatedMediaUrl(m.thumbnail_url)}
                        alt={m.filename}
                        style={{ width: 52, height: 36, objectFit: 'cover', borderRadius: 6, border: '1px solid var(--border)' }}
                      />
                    )}
                    <div>
                      <b>{m.filename}</b>
                      <small className="mono">{m.id}</small>
                    </div>
                  </div>
                </td>
                <td>
                  <span className="tag">{m.media_kind}</span>
                  <small>{m.mime_type}</small>
                </td>
                <td>{(m.size_bytes / 1024).toFixed(1)} KB</td>
                <td className="mono" style={{ fontSize: 10 }}>
                  {m.sha256.slice(0, 18)}…
                </td>
                <td>{fmtDate(m.created_at)}</td>
                <td>
                  <div className="pillrow">
                    <button className="outline" style={{ padding: '4px 8px', fontSize: 11 }} onClick={() => onCreateFromMedia(m.id, m.filename)}>
                      Investigate
                    </button>
                    {user.permissions.includes('investigations:archive') && (
                      <button
                        className="danger"
                        style={{ padding: '4px 8px', fontSize: 11 }}
                        onClick={() =>
                          onAction(async () => {
                            await apiRequest(`/media/${m.id}`, { method: 'DELETE' });
                            await onRefresh();
                          }, 'Media asset deleted.')
                        }
                      >
                        <Trash2 size={12} />
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  );
}

export function VisualForensicsView({
  mediaList,
  onAction,
}: {
  mediaList: AnyRecord[];
  onAction: (fn: () => Promise<any>, message?: string) => Promise<any>;
}) {
  const visualAssets = mediaList.filter((m) => m.media_kind === 'image' || m.media_kind === 'video');
  const [selectedId, setSelectedId] = useState(visualAssets[0]?.id || '');
  const [result, setResult] = useState<AnyRecord | null>(null);
  const [frameIdx, setFrameIdx] = useState(0);
  const videoRef = useRef<HTMLVideoElement | null>(null);

  const selectedAsset = visualAssets.find((m) => m.id === selectedId) || null;

  const runInspection = () => {
    if (!selectedId) return;
    onAction(async () => {
      const res = await apiRequest(`/forensics/visual/${selectedId}`, { method: 'POST' });
      setResult(res);
      setFrameIdx(0);
    }, 'Visual forensics inspection completed.');
  };

  const checks = result?.findings?.checks;
  const timeline: AnyRecord[] = checks?.frame_timeline || [];
  const activeFrame = timeline[frameIdx] || null;
  const ela = checks?.ela_and_pixel_checks;

  const jumpToFrame = (idx: number) => {
    const bounded = Math.max(0, Math.min(timeline.length - 1, idx));
    setFrameIdx(bounded);
    const fr = timeline[bounded];
    if (fr && videoRef.current && typeof fr.timestamp_seconds === 'number') {
      try {
        videoRef.current.currentTime = fr.timestamp_seconds;
      } catch {
        // ignore if metadata not loaded
      }
    }
  };

  return (
    <>
      <div className="pagehead">
        <div>
          <div className="eyebrow">VISUAL FORENSICS / 04</div>
          <h1>Visual Forensics Workbench</h1>
          <p>Image/video preview, frame-by-frame inspection, EXIF inconsistency, ELA, noise/FFT resampling, and copy-move checks.</p>
        </div>
        <div className="headactions">
          <select style={{ width: 'auto', minWidth: 240 }} value={selectedId} onChange={(e) => setSelectedId(e.target.value)}>
            <option value="">Select image or video asset…</option>
            {visualAssets.map((m) => (
              <option key={m.id} value={m.id}>
                {m.filename} ({m.mime_type})
              </option>
            ))}
          </select>
          <button className="primary" disabled={!selectedId} onClick={runInspection}>
            <Film size={15} /> Run Visual Inspection
          </button>
        </div>
      </div>

      {selectedAsset && (
        <section className="card cardpad mediaPreview" style={{ marginBottom: 16 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10, flexWrap: 'wrap', gap: 8 }}>
            <div>
              <b>{selectedAsset.filename}</b>
              <div className="muted mono">
                {selectedAsset.mime_type} · {(selectedAsset.size_bytes / 1024).toFixed(1)} KB · SHA-256: {selectedAsset.sha256}
              </div>
            </div>
            <span className="tag">{selectedAsset.media_kind.toUpperCase()}</span>
          </div>
          {selectedAsset.media_kind === 'image' ? (
            <img src={authenticatedMediaUrl(selectedAsset.url)} alt={selectedAsset.filename} />
          ) : (
            <video ref={videoRef} controls src={authenticatedMediaUrl(selectedAsset.url)} />
          )}
        </section>
      )}

      {!result ? (
        <div className="card empty">
          <Film size={28} />
          <p>Select an uploaded image or video asset above and click Run Visual Inspection.</p>
        </div>
      ) : (
        <>
          <div className="metricgrid">
            <div className="metric card">
              <span>Deepfake Classifier</span>
              <strong style={{ fontSize: 15 }}>{result.findings.result}</strong>
              <small>{checks?.model_adapter?.confidence_interpretation}</small>
            </div>
            <div className="metric card">
              <span>Detected MIME &amp; Dimensions</span>
              <strong style={{ fontSize: 15 }}>{checks?.detected_mime || '—'}</strong>
              <small>{checks?.dimensions ? `${checks.dimensions.width} × ${checks.dimensions.height} px` : 'Container media'}</small>
            </div>
            <div className="metric card">
              <span>Sampled Frames</span>
              <strong>{checks?.sampled_frames ?? 0}</strong>
              <small>Face detections: {checks?.face_detections ?? 0} ({checks?.face_detection})</small>
            </div>
            <div className="metric card">
              <span>Copy-Move / ELA</span>
              <strong style={{ fontSize: 15 }}>{ela?.copy_move?.indicator || ela?.pixel_analysis || 'N/A'}</strong>
              <small>ELA mean: {ela?.ela?.mean_error_level ?? 'N/A'} · Dup blocks: {ela?.copy_move?.non_flat_duplicate_16px_blocks ?? 0}</small>
            </div>
          </div>

          {timeline.length > 0 && (
            <section className="card cardpad" style={{ marginBottom: 16 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10, flexWrap: 'wrap', gap: 8 }}>
                <h2 style={{ margin: 0 }}>Frame-by-Frame Inspector ({timeline.length} sampled frames)</h2>
                <div className="pillrow">
                  <button className="outline" disabled={frameIdx <= 0} onClick={() => jumpToFrame(frameIdx - 1)}>
                    <ChevronLeft size={14} /> Prev
                  </button>
                  <span className="tag">
                    Frame #{activeFrame?.frame_index ?? 0} @ {activeFrame?.timestamp_seconds ?? 0}s
                  </span>
                  <button className="outline" disabled={frameIdx >= timeline.length - 1} onClick={() => jumpToFrame(frameIdx + 1)}>
                    Next <ChevronRight size={14} />
                  </button>
                </div>
              </div>
              <input
                type="range"
                min={0}
                max={Math.max(0, timeline.length - 1)}
                value={frameIdx}
                onChange={(e) => jumpToFrame(Number(e.target.value))}
                aria-label="Frame scrubber"
                style={{ width: '100%', marginBottom: 10 }}
              />
              {activeFrame && (
                <div className="grid two" style={{ marginBottom: 0 }}>
                  <div className="footnote" style={{ margin: 0 }}>
                    <b>Frame Signals:</b> Luminance={activeFrame.mean_luminance ?? '—'} · Temporal Diff={activeFrame.frame_diff_mean ?? '—'} · Faces={activeFrame.face_count ?? '—'} · Eye Proxies={activeFrame.eye_landmark_proxy_count ?? '—'}
                  </div>
                  <div className="footnote" style={{ margin: 0 }}>
                    <b>Frame SHA-256:</b> <span className="mono">{activeFrame.frame_sha256}</span>
                  </div>
                </div>
              )}
            </section>
          )}

          <div className="grid two">
            <section className="card cardpad">
              <h2 style={{ margin: '0 0 10px' }}>Region, Artifact &amp; Metadata Inspection</h2>
              {ela?.pixel_analysis === 'COMPLETED' && (
                <div className="evidenceitem" style={{ paddingLeft: 0, paddingRight: 0 }}>
                  <b>Pixel, Noise &amp; Artifact Signals</b>
                  <small>
                    Laplacian Variance: {ela.noise_resampling?.laplacian_variance ?? '—'} · FFT High-Freq Ratio:{' '}
                    {ela.noise_resampling?.fft_high_freq_ratio ?? '—'}
                  </small>
                  {ela.ela && (
                    <small>
                      ELA Mean={ela.ela.mean_error_level} · Max={ela.ela.max_error_level} · Std={ela.ela.std_error_level}
                    </small>
                  )}
                </div>
              )}
              {checks?.exif_inspection?.exif_inconsistencies?.length > 0 && (
                <div className="disclaimer" style={{ margin: '8px 0' }}>
                  <b>EXIF / Container Anomalies:</b> {checks.exif_inspection.exif_inconsistencies.join(' · ')}
                </div>
              )}
              <pre style={{ fontSize: 11, overflow: 'auto', maxHeight: 300, background: 'var(--bg-root)', padding: 12, borderRadius: 8 }}>
                {JSON.stringify({ exif_inspection: checks?.exif_inspection, ela_and_pixel_checks: ela, temporal_consistency: checks?.temporal_consistency }, null, 2)}
              </pre>
            </section>
            <section className="card cardpad">
              <h2 style={{ margin: '0 0 10px' }}>Frame Timeline Table &amp; Limitations</h2>
              {timeline.length ? (
                <div style={{ maxHeight: 240, overflowY: 'auto' }}>
                  <table>
                    <thead>
                      <tr>
                        <th>Frame</th>
                        <th>Time</th>
                        <th>Luminance</th>
                        <th>Diff</th>
                        <th>Faces</th>
                      </tr>
                    </thead>
                    <tbody>
                      {timeline.map((fr: AnyRecord, idx: number) => (
                        <tr key={fr.frame_index} className="clickable" onClick={() => jumpToFrame(idx)}>
                          <td>#{fr.frame_index}</td>
                          <td>{fr.timestamp_seconds}s</td>
                          <td>{fr.mean_luminance ?? '—'}</td>
                          <td>{fr.frame_diff_mean ?? '—'}</td>
                          <td>{fr.face_count ?? '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="muted">No video frame timeline (image asset or ffmpeg unavailable).</p>
              )}
              <div className="disclaimer" style={{ margin: '12px 0 0' }}>
                {(result.findings.limitations || []).join(' ')}
              </div>
            </section>
          </div>
        </>
      )}
    </>
  );
}

export function AudioIntelligenceView({
  mediaList,
  onAction,
}: {
  mediaList: AnyRecord[];
  onAction: (fn: () => Promise<any>, message?: string) => Promise<any>;
}) {
  const audioAssets = mediaList.filter((m) => m.media_kind === 'audio' || m.media_kind === 'video');
  const [selectedId, setSelectedId] = useState(audioAssets[0]?.id || '');
  const [result, setResult] = useState<AnyRecord | null>(null);
  const selectedAsset = audioAssets.find((m) => m.id === selectedId) || null;

  const runInspection = () => {
    if (!selectedId) return;
    onAction(async () => {
      setResult(await apiRequest(`/forensics/audio/${selectedId}`, { method: 'POST' }));
    }, 'Audio intelligence pipeline completed.');
  };

  const f = result?.findings;
  const sig = f?.signal_metrics;

  return (
    <>
      <div className="pagehead">
        <div>
          <div className="eyebrow">AUDIO INTELLIGENCE / 05</div>
          <h1>Audio Intelligence &amp; Spectrogram Workbench</h1>
          <p>Audio playback, waveform envelope, spectrogram heatmap, energy VAD segmentation, acoustic fingerprinting, and ASR/spoof adapters.</p>
        </div>
        <div className="headactions">
          <select style={{ width: 'auto', minWidth: 240 }} value={selectedId} onChange={(e) => setSelectedId(e.target.value)}>
            <option value="">Select audio or video asset…</option>
            {audioAssets.map((m) => (
              <option key={m.id} value={m.id}>
                {m.filename} ({m.mime_type})
              </option>
            ))}
          </select>
          <button className="primary" disabled={!selectedId} onClick={runInspection}>
            <AudioLines size={15} /> Run Audio Analysis
          </button>
        </div>
      </div>

      {selectedAsset && (
        <section className="card cardpad mediaPreview" style={{ marginBottom: 16 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
            <b>{selectedAsset.filename}</b>
            <span className="tag">{selectedAsset.mime_type}</span>
          </div>
          {selectedAsset.media_kind === 'audio' ? (
            <audio controls src={authenticatedMediaUrl(selectedAsset.url)} style={{ width: '100%' }} />
          ) : (
            <video controls src={authenticatedMediaUrl(selectedAsset.url)} />
          )}
        </section>
      )}

      {!result ? (
        <div className="card empty">
          <AudioLines size={28} />
          <p>Select an audio or video asset above and click Run Audio Analysis.</p>
        </div>
      ) : (
        <>
          <div className="metricgrid">
            <div className="metric card">
              <span>Synthetic Speech Model</span>
              <strong style={{ fontSize: 15 }}>{f.synthetic_audio_classifier}</strong>
              <small>Transcription: {f.transcription}</small>
            </div>
            <div className="metric card">
              <span>Duration &amp; Rate</span>
              <strong>{f.audio_duration_seconds ?? '—'}s</strong>
              <small>{sig?.sample_rate_hz ? `${sig.sample_rate_hz} Hz · ${sig.channels} ch` : f.audio_extraction}</small>
            </div>
            <div className="metric card">
              <span>Spectral Centroid / Rolloff</span>
              <strong style={{ fontSize: 17 }}>{sig?.spectral_centroid_hz ?? '—'} Hz</strong>
              <small>Rolloff: {sig?.spectral_rolloff_hz ?? '—'} Hz · Noise floor: {sig?.noise_floor_db ?? '—'} dB</small>
            </div>
            <div className="metric card">
              <span>Acoustic Fingerprint</span>
              <strong className="mono" style={{ fontSize: 14 }}>{sig?.acoustic_fingerprint || '—'}</strong>
              <small>VAD speech ratio: {sig?.vad?.speech_ratio ?? '—'}</small>
            </div>
          </div>

          <AudioCanvas waveform={sig?.waveform_preview || []} spectrogram={sig?.spectrogram_preview || []} />

          <div className="grid two">
            <section className="card cardpad">
              <h2 style={{ margin: '0 0 10px' }}>Voice Activity Segments ({sig?.vad?.segment_count ?? 0})</h2>
              {sig?.vad?.segments?.length ? (
                <div className="pillrow">
                  {sig.vad.segments.map((s: AnyRecord, idx: number) => (
                    <span className="tag" key={idx}>
                      {s.start_s}s → {s.end_s}s
                    </span>
                  ))}
                </div>
              ) : (
                <p className="muted">No active speech segments detected or decoding unavailable.</p>
              )}
              {f.transcript && (
                <div style={{ marginTop: 12 }}>
                  <b>Transcript:</b>
                  <p>{f.transcript}</p>
                </div>
              )}
              <div className="evidenceitem" style={{ paddingLeft: 0, paddingRight: 0, marginTop: 12 }}>
                <b>Speaker Segmentation / Diarization</b>
                <small>Status: {f.speaker_diarization || 'MODEL_UNAVAILABLE'}</small>
                {f.transcript_segments?.length > 0 ? (
                  f.transcript_segments.slice(0, 12).map((seg: AnyRecord, idx: number) => (
                    <div key={idx} className="muted">
                      [{seg.start}s–{seg.end}s] {seg.text}
                    </div>
                  ))
                ) : (
                  <p className="muted">Speaker diarization requires pyannote.audio; energy VAD segments are shown above.</p>
                )}
              </div>
            </section>
            <section className="card cardpad">
              <h2 style={{ margin: '0 0 10px' }}>Signal Limitations &amp; Interpretation</h2>
              <p className="muted">{f.interpretation}</p>
              <div className="disclaimer" style={{ margin: '10px 0 0' }}>
                {(f.limitations || []).join(' ')}
              </div>
            </section>
          </div>
        </>
      )}
    </>
  );
}

export function ProvenanceView({
  mediaList,
  onAction,
}: {
  mediaList: AnyRecord[];
  onAction: (fn: () => Promise<any>, message?: string) => Promise<any>;
}) {
  const [selectedId, setSelectedId] = useState(mediaList[0]?.id || '');
  const [result, setResult] = useState<AnyRecord | null>(null);

  return (
    <>
      <div className="pagehead">
        <div>
          <div className="eyebrow">CONTENT CREDENTIALS / 08</div>
          <h1>Media Provenance &amp; C2PA Inspection</h1>
          <p>Inspect SHA-256 identity, C2PA/JUMBF manifests, XMP edit history, X.509 trust store, and duplicate matches.</p>
        </div>
        <div className="headactions">
          <select style={{ width: 'auto', minWidth: 240 }} value={selectedId} onChange={(e) => setSelectedId(e.target.value)}>
            <option value="">Select stored media asset…</option>
            {mediaList.map((m) => (
              <option key={m.id} value={m.id}>
                {m.filename}
              </option>
            ))}
          </select>
          <button
            className="primary"
            disabled={!selectedId}
            onClick={() =>
              onAction(async () => {
                setResult(await apiRequest(`/provenance/inspect/${selectedId}`, { method: 'POST' }));
              }, 'Provenance inspection complete.')
            }
          >
            <ShieldCheck size={15} /> Inspect Provenance
          </button>
        </div>
      </div>

      {!result ? (
        <div className="card empty">
          <ShieldCheck size={28} />
          <p>Select a stored media asset to inspect C2PA manifests, XMP edit history, and SHA-256 provenance.</p>
        </div>
      ) : (
        <div className="grid two">
          <section className="card cardpad">
            <h2 style={{ margin: '0 0 10px' }}>Provenance Status: {result.findings.provenance}</h2>
            <p className="muted">{result.uncertainty}</p>
            <div className="evidenceitem" style={{ paddingLeft: 0, paddingRight: 0 }}>
              <b>SHA-256 File Hash</b>
              <code className="mono">{result.findings.sha256}</code>
              <small>Duplicate matches in repository: {result.findings.duplicate_count ?? 0}</small>
            </div>
            <div className="evidenceitem" style={{ paddingLeft: 0, paddingRight: 0 }}>
              <b>X.509 Trust Store</b>
              <small>
                Configured: {result.findings.trust_store?.configured ? 'Yes' : 'No'} · Certificates:{' '}
                {result.findings.trust_store?.certificate_count ?? 0}
              </small>
            </div>
            <div className="disclaimer" style={{ margin: '12px 0 0' }}>
              {(result.findings.limitations || []).join(' ')}
            </div>
          </section>
          <section className="card cardpad">
            <h2 style={{ margin: '0 0 10px' }}>C2PA / JUMBF &amp; XMP Metadata</h2>
            <pre style={{ fontSize: 11, background: 'var(--bg-root)', padding: 12, borderRadius: 8, overflow: 'auto', maxHeight: 360 }}>
              {JSON.stringify({ c2pa_scan: result.findings.c2pa_scan, xmp_metadata: result.findings.xmp_metadata, c2pa_sdk: result.findings.c2pa_sdk }, null, 2)}
            </pre>
          </section>
        </div>
      )}
    </>
  );
}
