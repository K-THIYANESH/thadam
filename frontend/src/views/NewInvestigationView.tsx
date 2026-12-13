import { useRef, useState } from 'react';
import { FileAudio, FileText, Image, Link2, Upload, Video } from 'lucide-react';
import { apiRequest } from '../api';

type ContentChoice = 'image' | 'video' | 'audio' | 'url' | 'claim';

interface NewInvestigationViewProps {
  onCreated: (investigationId: string) => void;
}

const ACCEPT_BY_TYPE: Record<'image' | 'video' | 'audio', string> = {
  image: '.jpg,.jpeg,.png,.webp,.gif,.bmp,image/*',
  video: '.mp4,.mov,.avi,.mkv,.webm,video/*',
  audio: '.mp3,.wav,.ogg,.flac,.m4a,audio/*',
};

export function NewInvestigationView({ onCreated }: NewInvestigationViewProps) {
  const [choice, setChoice] = useState<ContentChoice>('image');
  const [file, setFile] = useState<File | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [urlInput, setUrlInput] = useState('');
  const [claimInput, setClaimInput] = useState('');
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const isFileType = choice === 'image' || choice === 'video' || choice === 'audio';

  const handleFileSelect = (selected: File | null) => {
    setError(null);
    if (!selected) return;
    if (selected.size > 50 * 1024 * 1024) {
      setError('This file is larger than the 50 MB limit. Please choose a smaller file.');
      return;
    }
    setFile(selected);
    if (!title.trim()) {
      setTitle(selected.name.replace(/\.[^.]+$/, ''));
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (isFileType && !file) {
      setError('Please upload a file before starting the analysis.');
      return;
    }
    if (choice === 'url') {
      const trimmed = urlInput.trim();
      if (!trimmed || (!trimmed.startsWith('http://') && !trimmed.startsWith('https://'))) {
        setError('Please enter a valid website or social media link starting with http:// or https://.');
        return;
      }
    }
    if (choice === 'claim' && claimInput.trim().length < 5) {
      setError('Please enter at least a short sentence describing the claim you want to check.');
      return;
    }

    setSubmitting(true);
    try {
      let mediaId: string | undefined;
      if (isFileType && file) {
        const fd = new FormData();
        fd.append('file', file);
        const uploaded = await apiRequest<{ media_asset_id?: string; id?: string }>('/media/upload', {
          method: 'POST',
          body: fd,
        });
        mediaId = uploaded.media_asset_id || uploaded.id;
      }

      const payload: Record<string, unknown> = {
        title:
          title.trim() ||
          (choice === 'url'
            ? 'Link Investigation'
            : choice === 'claim'
              ? 'Claim Verification'
              : `${choice.charAt(0).toUpperCase() + choice.slice(1)} Check`),
        description: description.trim() || undefined,
        run_async: true,
      };

      if (mediaId) payload.media_asset_id = mediaId;
      if (choice === 'url') payload.submitted_url = urlInput.trim();
      if (choice === 'claim') payload.submitted_claim = claimInput.trim();

      const created = await apiRequest<{ id: string }>('/investigations', {
        method: 'POST',
        body: JSON.stringify(payload),
      });

      onCreated(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to start the investigation. Please try again.');
    } finally {
      setSubmitting(false);
    }
  };

  const choices: { id: ContentChoice; label: string; icon: JSX.Element }[] = [
    { id: 'image', label: 'Image', icon: <Image size={18} /> },
    { id: 'video', label: 'Video', icon: <Video size={18} /> },
    { id: 'audio', label: 'Audio', icon: <FileAudio size={18} /> },
    { id: 'url', label: 'Website or Social Media URL', icon: <Link2 size={18} /> },
    { id: 'claim', label: 'Text or Suspicious Claim', icon: <FileText size={18} /> },
  ];

  return (
    <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 20, maxWidth: 780, margin: '0 auto' }}>
      <div>
        <h1 style={{ margin: 0, fontSize: '1.5rem', fontWeight: 700 }}>Start a New Investigation</h1>
        <p style={{ margin: '6px 0 0', color: 'var(--text-muted)' }}>
          Upload an image, video, or audio file, or submit a link or claim you want THADAM to examine.
        </p>
      </div>

      {/* Step A */}
      <div className="card">
        <h2 style={{ margin: '0 0 12px', fontSize: '1.05rem' }}>Step 1 — What do you want to check?</h2>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
          {choices.map((c) => {
            const active = choice === c.id;
            return (
              <button
                key={c.id}
                type="button"
                className={`btn ${active ? 'btn-primary' : 'btn-secondary'}`}
                onClick={() => {
                  setChoice(c.id);
                  setFile(null);
                  setError(null);
                }}
              >
                {c.icon}
                {c.label}
              </button>
            );
          })}
        </div>
      </div>

      {/* Step B */}
      <div className="card">
        <h2 style={{ margin: '0 0 12px', fontSize: '1.05rem' }}>Step 2 — Submit your content</h2>

        {isFileType && (
          <>
            <div
              className={`dropzone ${dragOver ? 'drag-over' : ''}`}
              onDragOver={(e) => {
                e.preventDefault();
                setDragOver(true);
              }}
              onDragLeave={() => setDragOver(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragOver(false);
                handleFileSelect(e.dataTransfer.files?.[0] || null);
              }}
              onClick={() => fileRef.current?.click()}
            >
              <Upload size={28} style={{ color: 'var(--primary)', marginBottom: 8 }} />
              {file ? (
                <div>
                  <div style={{ fontWeight: 600 }}>{file.name}</div>
                  <div style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>
                    {(file.size / (1024 * 1024)).toFixed(2)} MB — Click to choose a different file
                  </div>
                </div>
              ) : (
                <div>
                  <div style={{ fontWeight: 600 }}>Drag and drop your {choice} file here</div>
                  <div style={{ fontSize: '0.85rem', color: 'var(--text-muted)', marginTop: 4 }}>
                    or click to browse from your device (maximum 50 MB)
                  </div>
                </div>
              )}
            </div>
            <input
              ref={fileRef}
              type="file"
              accept={ACCEPT_BY_TYPE[choice as 'image' | 'video' | 'audio']}
              style={{ display: 'none' }}
              onChange={(e) => handleFileSelect(e.target.files?.[0] || null)}
            />
          </>
        )}

        {choice === 'url' && (
          <div>
            <label style={{ display: 'block', fontSize: '0.9rem', fontWeight: 500, marginBottom: 6 }}>
              Website or social media link
            </label>
            <input
              className="input"
              type="url"
              placeholder="https://example.com/post/123"
              value={urlInput}
              onChange={(e) => setUrlInput(e.target.value)}
            />
          </div>
        )}

        {choice === 'claim' && (
          <div>
            <label style={{ display: 'block', fontSize: '0.9rem', fontWeight: 500, marginBottom: 6 }}>
              Claim or text to check
            </label>
            <textarea
              className="textarea"
              rows={4}
              placeholder="Paste the suspicious statement or claim here..."
              value={claimInput}
              onChange={(e) => setClaimInput(e.target.value)}
            />
          </div>
        )}
      </div>

      {/* Step C */}
      <div className="card">
        <h2 style={{ margin: '0 0 12px', fontSize: '1.05rem' }}>Step 3 — Investigation details (optional)</h2>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div>
            <label style={{ display: 'block', fontSize: '0.9rem', fontWeight: 500, marginBottom: 6 }}>
              Investigation title
            </label>
            <input
              className="input"
              type="text"
              placeholder="Give this check a short name"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          </div>
          <div>
            <label style={{ display: 'block', fontSize: '0.9rem', fontWeight: 500, marginBottom: 6 }}>
              Short description
            </label>
            <textarea
              className="textarea"
              rows={2}
              placeholder="Optional notes about where you found this content"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </div>
        </div>
      </div>

      {error && (
        <div
          style={{
            padding: '12px 16px',
            borderRadius: 10,
            background: 'var(--danger-soft)',
            color: 'var(--danger)',
            border: '1px solid #fecaca',
            fontWeight: 500,
          }}
        >
          {error}
        </div>
      )}

      {/* Step D */}
      <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
        <button className="btn btn-primary btn-lg" type="submit" disabled={submitting}>
          {submitting ? 'Starting Analysis...' : 'Analyze Content'}
        </button>
      </div>
    </form>
  );
}
