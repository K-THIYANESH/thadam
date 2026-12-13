import { useEffect, useRef } from 'react';

interface Props {
  waveform?: number[];
  spectrogram?: number[][];
}

export function AudioCanvas({ waveform = [], spectrogram = [] }: Props) {
  const waveRef = useRef<HTMLCanvasElement | null>(null);
  const specRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = waveRef.current;
    if (!canvas || !waveform.length) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const w = canvas.width;
    const h = canvas.height;
    ctx.fillStyle = '#060913';
    ctx.fillRect(0, 0, w, h);
    ctx.strokeStyle = '#1e2d4a';
    ctx.beginPath();
    ctx.moveTo(0, h / 2);
    ctx.lineTo(w, h / 2);
    ctx.stroke();

    const barW = Math.max(2, w / waveform.length - 2);
    const peak = Math.max(0.01, ...waveform);
    waveform.forEach((v, i) => {
      const amp = Math.max(2, (v / peak) * (h * 0.44));
      const x = (i / waveform.length) * w;
      ctx.fillStyle = '#38bdf8';
      ctx.fillRect(x, h / 2 - amp, barW, amp * 2);
    });
  }, [waveform]);

  useEffect(() => {
    const canvas = specRef.current;
    if (!canvas || !spectrogram.length) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const rows = spectrogram.length;
    const cols = spectrogram[0]?.length || 1;
    const cellW = canvas.width / cols;
    const cellH = canvas.height / rows;

    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        const val = Math.max(0, Math.min(1, spectrogram[rows - 1 - r][c] ?? 0));
        const hue = 220 - val * 185; // dark blue -> cyan -> amber
        const light = 10 + val * 52;
        ctx.fillStyle = `hsl(${hue}, 88%, ${light}%)`;
        ctx.fillRect(c * cellW, r * cellH, Math.ceil(cellW), Math.ceil(cellH));
      }
    }
  }, [spectrogram]);

  return (
    <div className="grid two">
      <div className="canvaswrap">
        <div className="muted" style={{ marginBottom: 6 }}>Waveform Amplitude Envelope ({waveform.length} buckets)</div>
        {waveform.length ? (
          <canvas ref={waveRef} width={560} height={130} aria-label="Audio waveform visualization" />
        ) : (
          <div className="muted">No waveform envelope extracted.</div>
        )}
      </div>
      <div className="canvaswrap">
        <div className="muted" style={{ marginBottom: 6 }}>Spectrogram Energy Matrix (dB normalized)</div>
        {spectrogram.length ? (
          <canvas ref={specRef} width={560} height={130} aria-label="Audio spectrogram heatmap" />
        ) : (
          <div className="muted">No spectrogram matrix extracted.</div>
        )}
      </div>
    </div>
  );
}
