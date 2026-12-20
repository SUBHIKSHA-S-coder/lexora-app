import { AnimatePresence, motion } from "framer-motion";
import { AlertCircle, CheckCircle2, UploadCloud } from "lucide-react";
import { forwardRef, useEffect, useImperativeHandle, useState } from "react";
import { useDropzone } from "react-dropzone";
import { useUI } from "../context/UIContext";
import { errorMessage } from "../services/api";
import { uploadDocuments } from "../services/documentService";

const ACCEPT = {
  "application/pdf": [".pdf"],
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": [".docx"],
  "image/png": [".png"], "image/jpeg": [".jpg", ".jpeg"], "image/tiff": [".tif", ".tiff"],
};

/** Drag-and-drop upload. `compact` hides the panel (the dashboard's Upload button opens the picker via ref.open()). */
const UploadZone = forwardRef(function UploadZone({ onUploaded, compact = false, maxMb = 15 }, ref) {
  const { toast } = useUI();
  const [progress, setProgress] = useState(null);   // real upload percentage from the browser, or null
  const [sending, setSending] = useState([]);        // names of the files in the current upload
  const [result, setResult] = useState(null);        // { ok, text } shown for a few seconds after an upload
  useEffect(() => {
    if (!result) return;
    const t = setTimeout(() => setResult(null), 4000);
    return () => clearTimeout(t);
  }, [result]);

  async function send(files, rejected) {
    rejected.forEach((r) => toast(`${r.file.name}: ${r.errors[0]?.code === "file-too-large" ? `larger than ${maxMb} MB` : "use PDF, DOCX or an image"}`));
    if (!files.length) return;
    setProgress(0);
    setSending(files.map((f) => f.name));
    try {
      const r = await uploadDocuments(files, setProgress);
      r.errors?.forEach((e) => toast(`${e.filename}: ${e.error}`));
      if (r.documents.length) toast(`${r.documents.length} document${r.documents.length > 1 ? "s" : ""} submitted for processing`);
      setResult(r.documents.length
        ? { ok: true, text: `${r.documents.length} document${r.documents.length > 1 ? "s" : ""} sent to the agents${r.errors?.length ? `, ${r.errors.length} not accepted` : ""}` }
        : { ok: false, text: r.errors?.[0] ? `${r.errors[0].filename}: ${r.errors[0].error}` : "Nothing was uploaded" });
      onUploaded?.(r.documents);
    } catch (e) {
      toast(errorMessage(e));
      setResult({ ok: false, text: errorMessage(e) });
    } finally {
      setProgress(null);
      setSending([]);
    }
  }

  const { getRootProps, getInputProps, isDragActive, open } = useDropzone({
    onDrop: send, accept: ACCEPT, maxSize: maxMb * 1024 * 1024, multiple: true, noClick: compact,
  });
  useImperativeHandle(ref, () => ({ open }), [open]);

  if (compact) return <div {...getRootProps()} className="hidden"><input {...getInputProps()} /></div>;

  return (
    <div {...getRootProps()}
      className={`group relative grid cursor-pointer place-items-center gap-2 overflow-hidden rounded-xl border border-dashed px-6 py-9 text-center transition-[border-color,background-color,transform] duration-300
        ${isDragActive ? "scale-[1.01] border-accent bg-accent-soft" : "border-[#C3CDDC] bg-sheet hover:border-accent/60 hover:bg-subtle"}`}>
      <input {...getInputProps()} />
      <motion.span animate={isDragActive ? { y: -4, scale: 1.06 } : { y: 0, scale: 1 }}
        className="grid h-12 w-12 place-items-center rounded-xl bg-accent-soft text-accent transition-transform group-hover:-translate-y-0.5"><UploadCloud size={24} /></motion.span>
      <p className="text-[16px] font-semibold">{isDragActive ? "Release to upload" : <>Drag files here or <span className="text-accent">browse</span></>}</p>
      <p className="text-[13.5px] text-muted">PDF, DOCX, PNG, JPG or TIFF, up to {maxMb} MB each. Several at once is fine.</p>
      <AnimatePresence>
        {result && progress === null && (
          <motion.p key={result.text} role="status" initial={{ opacity: 0, y: 6, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -4 }} transition={{ type: "spring", stiffness: 420, damping: 30 }}
            className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-[13px] font-medium ${result.ok ? "bg-[#E6F4EC] text-approve" : "bg-[#FCEBEE] text-reject"}`}>
            {result.ok ? <CheckCircle2 size={15} /> : <AlertCircle size={15} />}{result.text}
          </motion.p>
        )}
      </AnimatePresence>
      {progress !== null && (
        <>
          <p className="text-[13px] font-medium text-accent" role="status" aria-live="polite">
            {progress < 100
              ? `Uploading ${sending.length > 1 ? `${sending.length} files` : sending[0] || "file"}: ${Math.round(progress)}%`
              : "Uploaded. The server is checking the files…"}
          </p>
          {sending.length > 1 && (
            <ul className="flex max-w-full flex-wrap justify-center gap-1.5">
              {sending.slice(0, 6).map((n, i) => (
                <motion.li key={n + i} initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.04 }}
                  className="max-w-[180px] truncate rounded-full bg-accent-soft px-2.5 py-0.5 text-[12px] text-accent">{n}</motion.li>
              ))}
              {sending.length > 6 && <li className="text-[12px] text-muted">+{sending.length - 6} more</li>}
            </ul>
          )}
          <div className="absolute inset-x-0 bottom-0 h-1 bg-paper"><motion.div className="h-full bg-accent" animate={{ width: `${progress}%` }} transition={{ ease: "easeOut" }} /></div>
        </>
      )}
    </div>
  );
});

export default UploadZone;
