import { useRef, useState, type DragEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { errText, useToast } from "../hooks";
import { formatBytes } from "../lib/citations";
import type { Doc, PublicConfig } from "../types";

const LABEL: Record<Doc["status"], string> = {
  pending: "Queued", processing: "Indexing…", ready: "Ready", failed: "Failed",
};

interface PanelProps {
  config?: PublicConfig; open: boolean; onClose: () => void;
  scope: string[]; onScope: (ids: string[]) => void;
}

export function DocumentsPanel({ config, open, onClose, scope, onScope }: PanelProps) {
  const qc = useQueryClient();
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const [drag, setDrag] = useState(false);
  const [uploading, setUploading] = useState(0);

  const docs = useQuery({
    queryKey: ["documents"], queryFn: api.documents,
    // poll only while something is still being indexed
    refetchInterval: (q) => (q.state.data?.some((d) => d.status === "pending" || d.status === "processing") ? 1500 : false),
  });
  const remove = useMutation({
    mutationFn: api.deleteDocument,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["documents"] }),
    onError: (e) => toast("error", errText(e)),
  });

  async function upload(files: FileList | File[]) {
    const max = (config?.max_upload_mb ?? 25) * 1024 * 1024;
    for (const f of Array.from(files)) {
      if (!f.name.toLowerCase().endsWith(".pdf")) { toast("error", `${f.name}: only PDF files are supported.`); continue; }
      if (f.size > max) { toast("error", `${f.name}: larger than ${config?.max_upload_mb ?? 25} MB.`); continue; }
      setUploading((n) => n + 1);
      try {
        await api.uploadDocument(f);
        await qc.invalidateQueries({ queryKey: ["documents"] });
      } catch (e) { toast("error", `${f.name}: ${errText(e)}`); }
      finally { setUploading((n) => n - 1); }
    }
  }

  const onDrop = (e: DragEvent) => { e.preventDefault(); setDrag(false); if (e.dataTransfer.files.length) void upload(e.dataTransfer.files); };

  return (
    <aside className={`docs ${open ? "open" : ""}`} aria-label="Knowledge base">
      <div className="docs-head">
        <h2>Knowledge base</h2>
        <button className="icon-btn mobile-only" onClick={onClose} aria-label="Close documents">×</button>
      </div>

      <div className={`drop ${drag ? "over" : ""}`} role="button" tabIndex={0}
        onClick={() => input.current?.click()} onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)} onDrop={onDrop}>
        <input ref={input} type="file" accept="application/pdf,.pdf" multiple hidden
          onChange={(e) => { if (e.target.files) void upload(e.target.files); e.target.value = ""; }} />
        <strong>{uploading ? `Uploading ${uploading}…` : "Drop PDFs here"}</strong>
        <span className="muted small">or click to browse · up to {config?.max_upload_mb ?? 25} MB each</span>
      </div>

      {(docs.data?.filter((d) => d.status === "ready").length ?? 0) > 0 && (
        <div className="scopebar small">
          <span>{scope.length ? `Searching ${scope.length} selected` : "Searching all documents"}</span>
          {scope.length > 0 && <button className="link" onClick={() => onScope([])}>Clear</button>}
        </div>
      )}
      <ul className="doclist">
        {docs.isLoading && [0, 1].map((i) => <li key={i} className="skeleton tall" />)}
        {docs.isError && <li className="muted small pad">Couldn't load documents. <button className="link" onClick={() => docs.refetch()}>Retry</button></li>}
        {docs.data?.length === 0 && <li className="muted small pad">No documents yet. Upload a PDF to get started.</li>}
        {docs.data?.map((d) => (
          <li key={d.id} className="doc">
            {d.status === "ready" && (
              <input type="checkbox" className="pick" checked={scope.includes(d.id)} aria-label={`Search only in ${d.filename}`}
                title="Limit questions to the documents you tick"
                onChange={(e) => onScope(e.target.checked ? [...scope, d.id] : scope.filter((x) => x !== d.id))} />
            )}
            <div className="doc-main">
              <a className="doc-name" href={api.documentFileUrl(d.id)} target="_blank" rel="noopener noreferrer" title={d.filename}>{d.filename}</a>
              <div className="muted small">
                {formatBytes(d.size_bytes)}{d.status === "ready" && ` · ${d.pages} pages · ${d.chunks} chunks`}
              </div>
              {d.status === "failed" && <div className="doc-error small">{d.error}</div>}
            </div>
            <span className={`badge ${d.status}`}>{(d.status === "processing" || d.status === "pending") && <i className="spin" />}{LABEL[d.status]}</span>
            <button className="icon-btn" aria-label={`Delete ${d.filename}`}
              onClick={() => { if (window.confirm(`Delete “${d.filename}”? Its indexed content is removed too.`)) remove.mutate(d.id); }}>🗑</button>
          </li>
        ))}
      </ul>
    </aside>
  );
}
