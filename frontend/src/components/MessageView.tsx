import { memo, useState } from "react";
import ReactMarkdown from "react-markdown";
import { api } from "../api/client";
import { citeify, relevance } from "../lib/citations";
import type { Message, Source } from "../types";

function SourceCard({ s, open, onToggle }: { s: Source; open: boolean; onToggle: () => void }) {
  return (
    <div id={`src-${s.n}`} className={`source ${open ? "open" : ""}`}>
      <button className="source-head" onClick={onToggle} aria-expanded={open}>
        <span className="cite static">{s.n}</span>
        <span className="source-name" title={s.filename}>{s.filename}</span>
        <span className="muted small">p.{s.page}</span>
        <span className="match" title={`cosine distance ${s.distance}`}>{relevance(s.distance)}% match</span>
      </button>
      {open && (
        <div className="source-body">
          <p>{s.snippet}{s.snippet.length >= 600 ? "…" : ""}</p>
          <a href={api.documentFileUrl(s.doc_id, s.page)} target="_blank" rel="noopener noreferrer">Open page {s.page} in the PDF ↗</a>
        </div>
      )}
    </div>
  );
}

interface Props { m: Message; isLast: boolean; onRate: (id: number, v: 1 | -1) => void; onRetry?: () => void; onRegenerate?: () => void }

function MessageViewImpl({ m, isLast, onRate, onRetry, onRegenerate }: Props) {
  const [openSrc, setOpenSrc] = useState<number | null>(null);
  const [copied, setCopied] = useState(false);

  if (m.role === "user") return <div className="msg user"><div className="bubble">{m.content}</div></div>;

  const streaming = m.status === "streaming";
  const waiting = streaming && !m.content;
  const persisted = typeof m.id === "number";

  async function copy() {
    try { await navigator.clipboard.writeText(m.content); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { /* clipboard blocked */ }
  }

  return (
    <div className="msg assistant">
      <div className={`bubble ${m.refused ? "refused" : ""}`}>
        {waiting && (
          <div className="thinking" role="status">
            <span className="dots"><i /><i /><i /></span>
            {m.sources.length ? `Reading ${m.sources.length} passages…` : "Searching your documents…"}
          </div>
        )}
        {m.content && (
          <div className="prose" aria-live={streaming ? "polite" : "off"}>
            <ReactMarkdown
              disallowedElements={["img"]}
              components={{
                a: ({ href, children }) => {
                  const n = href?.startsWith("#cite-") ? Number(href.slice(6)) : null;
                  return n ? (
                    <button className="cite" onClick={() => { setOpenSrc(n); document.getElementById(`src-${n}`)?.scrollIntoView({ block: "nearest", behavior: "smooth" }); }}
                      aria-label={`Source ${n}`}>{children}</button>
                  ) : <span>{children}</span>;      // never render model-provided links
                },
              }}
            >
              {citeify(m.content, m.sources.length)}
            </ReactMarkdown>
            {streaming && <span className="caret" aria-hidden />}
          </div>
        )}
        {m.status === "cancelled" && <div className="note">Stopped.</div>}
        {m.status === "error" && (
          <div className="note error" role="alert">
            {m.error ?? "The answer could not be completed."}
            {isLast && onRetry && <button className="link" onClick={onRetry}>Try again</button>}
          </div>
        )}
      </div>

      {m.sources.length > 0 && (
        <div className="sources" aria-label="Sources">
          <div className="sources-title">Sources</div>
          {m.sources.map((s) => <SourceCard key={s.n} s={s} open={openSrc === s.n} onToggle={() => setOpenSrc(openSrc === s.n ? null : s.n)} />)}
        </div>
      )}

      {!streaming && m.content && (
        <div className="actions">
          <button className="icon-btn" onClick={copy} aria-label="Copy answer">{copied ? "✓ Copied" : "Copy"}</button>
          {isLast && onRegenerate && <button className="icon-btn" onClick={onRegenerate} aria-label="Regenerate answer">↻ Regenerate</button>}
          {persisted && (
            <>
              <button className={`icon-btn ${m.feedback === 1 ? "on" : ""}`} aria-pressed={m.feedback === 1} aria-label="Helpful" onClick={() => onRate(m.id as number, 1)}>👍</button>
              <button className={`icon-btn ${m.feedback === -1 ? "on" : ""}`} aria-pressed={m.feedback === -1} aria-label="Not helpful" onClick={() => onRate(m.id as number, -1)}>👎</button>
            </>
          )}
        </div>
      )}
    </div>
  );
}

export const MessageView = memo(MessageViewImpl);
