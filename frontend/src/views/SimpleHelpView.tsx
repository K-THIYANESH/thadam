import { BookOpen, HelpCircle, Upload, CheckCircle2 } from 'lucide-react';

export function SimpleHelpView() {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20, maxWidth: 820, margin: '0 auto' }}>
      <div>
        <h1 style={{ margin: 0, fontSize: '1.5rem', fontWeight: 700 }}>Help & User Guide</h1>
        <p style={{ margin: '4px 0 0', color: 'var(--text-muted)' }}>
          Learn how to submit content, track analysis, and understand your results.
        </p>
      </div>

      <div className="card">
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
          <BookOpen size={20} style={{ color: 'var(--primary)' }} />
          <h2 style={{ margin: 0, fontSize: '1.1rem' }}>Getting Started</h2>
        </div>
        <ol style={{ margin: 0, paddingLeft: 20, color: 'var(--text-muted)', display: 'flex', flexDirection: 'column', gap: 6 }}>
          <li>Click <strong>Start New Investigation</strong> from the Home screen.</li>
          <li>Choose what you want to check: an image, video, audio file, website link, or text claim.</li>
          <li>Upload your file or paste the link/claim, then click <strong>Analyze Content</strong>.</li>
          <li>Wait for the checks to finish (you can leave the page and return anytime).</li>
          <li>Review the plain-language summary, supporting evidence, and download a PDF report.</li>
        </ol>
      </div>

      <div className="card">
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
          <Upload size={20} style={{ color: 'var(--primary)' }} />
          <h2 style={{ margin: 0, fontSize: '1.1rem' }}>How to Submit Content</h2>
        </div>
        <p style={{ margin: 0, color: 'var(--text-muted)' }}>
          You can upload images (JPG, PNG, WEBP, GIF), videos (MP4, MOV, AVI, WEBM), or audio files (MP3, WAV, OGG, M4A)
          up to 50 MB, or paste a public website/social media URL or suspicious claim.
        </p>
      </div>

      <div className="card">
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
          <CheckCircle2 size={20} style={{ color: 'var(--primary)' }} />
          <h2 style={{ margin: 0, fontSize: '1.1rem' }}>Understanding Results</h2>
        </div>
        <ul style={{ margin: 0, paddingLeft: 20, color: 'var(--text-muted)', display: 'flex', flexDirection: 'column', gap: 6 }}>
          <li><strong>Evidence supports authenticity:</strong> Available checks found no strong signs of manipulation.</li>
          <li><strong>Signs of possible manipulation:</strong> One or more checks found unusual patterns that warrant caution.</li>
          <li><strong>Conflicting evidence:</strong> Different checks produced mixed signals.</li>
          <li><strong>Not enough information / Unable to reach a reliable conclusion:</strong> More context or a better quality file is needed.</li>
        </ul>
      </div>

      <div className="card">
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
          <HelpCircle size={20} style={{ color: 'var(--primary)' }} />
          <h2 style={{ margin: 0, fontSize: '1.1rem' }}>Frequently Asked Questions</h2>
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12, color: 'var(--text-muted)' }}>
          <div>
            <strong style={{ color: 'var(--text)' }}>Does THADAM prove that content is fake?</strong>
            <p style={{ margin: '4px 0 0' }}>
              No automated tool can provide 100% proof on its own. THADAM highlights indicators and supporting evidence to help you make an informed decision.
            </p>
          </div>
          <div>
            <strong style={{ color: 'var(--text)' }}>Where can I read the complete user manual?</strong>
            <p style={{ margin: '4px 0 0' }}>
              Full documentation is available in the project&apos;s <code>docs/user-guide/USER_MANUAL.md</code> folder.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
