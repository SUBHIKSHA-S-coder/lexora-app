import { AnimatePresence, motion } from "framer-motion";
import { AlertCircle, ArrowUp, Check, Cpu, ListChecks, MessagesSquare, Mic, Square, Volume2, VolumeX, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useAuth } from "../context/AuthContext";
import { useUI } from "../context/UIContext";
import { errorMessage } from "../services/api";
import { assistantEngine, chatHistory, sendChat } from "../services/documentService";
import { typeLabel } from "../utils/format";
import { canListen, canSpeak, listen, speak, stopSpeaking } from "../utils/speech";
import { EASE } from "./motion";
import StatusBadge from "./StatusBadge";

const START = {
  en: ["Show pending documents", "Recently uploaded", "Summary", "How do I upload?"],
  ta: ["நிலுவை ஆவணங்கள் காட்டு", "சமீபத்திய ஆவணங்கள்", "சுருக்கம்", "எப்படி பதிவேற்றுவது?"],
};
const TEXT = {
  en: { placeholder: "Ask about a document", listening: "Listening… speak now", hello: (n, scope) => `Hello ${n}! How can I help you today? Ask about ${scope} documents, for example "status of INV-2024-10012" or "why was CON-3045 escalated".` },
  ta: { placeholder: "ஒரு ஆவணம் பற்றிக் கேளுங்கள்", listening: "கேட்கிறேன்… இப்போது பேசுங்கள்", hello: (n) => `வணக்கம் ${n}! இன்று நான் எப்படி உதவலாம்? உதாரணமாக "நிராகரிக்கப்பட்ட ஆவணங்கள் காட்டு" அல்லது "INV-2024-10012 நிலை" என்று கேளுங்கள். பேச மைக் பொத்தானை அழுத்துங்கள்.` },
};
const store = {
  get: (k, d) => { try { return localStorage.getItem(k) ?? d; } catch { return d; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* not kept: fine */ } },
};
/** "Dr. M. Priya" -> "Priya", "R J Jaya Dharshani" -> "Jaya": skip titles and initials. */
const firstName = (n = "") => n.split(/\s+/).find((p) => p.replace(/\./g, "").length > 2 && !/^(dr|mr|mrs|ms|prof)\.?$/i.test(p)) || n;

function Message({ m, onOpen }) {
  const mine = m.who === "me";
  return (
    <motion.div layout initial={{ opacity: 0, y: 10, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ duration: 0.28, ease: EASE }}
      className={`flex max-w-[88%] flex-col ${mine ? "items-end self-end" : "items-start self-start"}`}>
      <div className={`whitespace-pre-wrap rounded-2xl px-3.5 py-2.5 text-[14px] leading-relaxed ${mine
        ? "rounded-br-md bg-ink text-white" : m.error ? "rounded-bl-md border border-reject/20 bg-[#FDF1F3] text-reject" : "rounded-bl-md border border-rule bg-sheet"}`}>
        {m.text}
      </div>
      {m.cards?.length > 0 && (
        <div className="mt-1.5 w-full">
          <p className="mb-1 px-1 text-[11.5px] font-semibold text-muted">Sources</p>
          <div className="grid gap-1.5">
            {m.cards.map((c, i) => (
              <motion.button key={c.id} onClick={() => onOpen(c.id)} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.08 * i }}
                className="flex w-full items-center justify-between gap-2 rounded-lg border border-rule bg-sheet px-3 py-2 text-left text-[13px] transition-colors hover:border-accent/50 hover:bg-subtle">
                <span className="min-w-0 truncate"><b className="font-semibold">{c.reference}</b> <span className="text-muted">{typeLabel(c.document_type)}</span></span>
                <StatusBadge status={c.status} />
              </motion.button>
            ))}
          </div>
        </div>
      )}
      {!mine && m.engine && (
        <span className="mt-1 flex items-center gap-1 px-1 text-[11px] text-muted" title={m.engine === "llm" ? "Written by the language model from your documents" : "Answered by the built-in rules"}>
          {m.engine === "llm" ? <><Cpu size={11} /> AI answer</> : <><ListChecks size={11} /> Rule-based answer</>}
        </span>
      )}
      {mine && (
        <span className="mt-1 flex items-center gap-1 px-1 text-[11px] text-muted">
          {m.state === "failed" ? <><AlertCircle size={11} className="text-reject" /> Not delivered</> : m.state === "sending" ? "Sending" : <><Check size={11} /> Delivered</>}
        </span>
      )}
    </motion.div>
  );
}

/** Assistant panel. Answers come from the backend, scoped to the documents this user may see. */
export default function Chatbot() {
  const { user } = useAuth();
  const { openDocument, chatOpen: open, setChatOpen: setOpen } = useUI();
  const [msgs, setMsgs] = useState([]);
  const [lang, setLangState] = useState(() => (store.get("lexora-chat-lang", "en") === "ta" ? "ta" : "en"));
  const [readAloud, setReadAloud] = useState(() => store.get("lexora-chat-voice", "off") === "on");
  const [listening, setListening] = useState(false);
  const [voiceNote, setVoiceNote] = useState("");
  const stopListening = useRef(null);
  const [chips, setChips] = useState(START[lang]);
  const [text, setText] = useState("");
  const [typing, setTyping] = useState(false);
  const [historyLoaded, setHistoryLoaded] = useState(false);
  const [engine, setEngine] = useState(null);
  const log = useRef(null);
  const input = useRef(null);
  const busy = useRef(false);            // set synchronously: a double click or Enter+click sends once

  useEffect(() => {
    if (!open) return;
    const saved = store.get("lexora-chat-lang", "en") === "ta" ? "ta" : "en";     // may have changed in Settings
    if (saved !== lang) { setLangState(saved); setChips(START[saved]); }
    setTimeout(() => input.current?.focus(), 200);
    assistantEngine().then(setEngine).catch(() => setEngine(null));
    if (historyLoaded) return;
    setHistoryLoaded(true);
    chatHistory().then((h) => {
      const past = h.flatMap((m) => [{ who: "me", text: m.message, state: "sent" }, { who: "bot", text: m.response, engine: m.engine }]);
      const scope = user.role === "employee" ? "your" : user.role === "manager" ? "your and your department's" : "any";
      setMsgs([...past, { who: "bot", text: TEXT[lang].hello(firstName(user.name), scope) }]);
    }).catch(() => setMsgs([{ who: "bot", text: "Ask about the status of a document or why it was decided." }]));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, user, historyLoaded]);

  useEffect(() => () => { stopListening.current?.(); stopSpeaking(); }, []);
  useEffect(() => { if (!open) { stopListening.current?.(); stopSpeaking(); } }, [open]);

  function setLang(l) {
    setLangState(l);
    store.set("lexora-chat-lang", l);
    setChips(START[l]);
    setVoiceNote("");
  }

  function toggleReadAloud() {
    const next = !readAloud;
    setReadAloud(next);
    store.set("lexora-chat-voice", next ? "on" : "off");
    if (!next) stopSpeaking();
  }

  function toggleMic() {
    if (listening) { stopListening.current?.(); return; }
    stopSpeaking();
    setVoiceNote("");
    setListening(true);
    stopListening.current = listen(lang, {
      onText: (t, final) => { setText(t); if (final && t) { stopListening.current?.(); ask(t); } },
      onEnd: () => setListening(false),
      onError: (msg) => { setVoiceNote(msg); setListening(false); },
    });
  }

  useEffect(() => { log.current?.scrollTo({ top: log.current.scrollHeight, behavior: "smooth" }); }, [msgs, typing]);

  async function ask(q) {
    if (!q.trim() || busy.current) return;
    busy.current = true;
    const id = Date.now();
    setMsgs((m) => [...m, { id, who: "me", text: q, state: "sending" }]);
    setText("");
    setTyping(true);
    try {
      const r = await sendChat(q, lang);
      setMsgs((m) => [...m.map((x) => (x.id === id ? { ...x, state: "sent" } : x)), { who: "bot", text: r.reply, cards: r.cards, engine: r.engine }]);
      setChips(r.suggestions?.length ? r.suggestions : START[lang]);
      if (readAloud && !speak(r.reply, lang)) setVoiceNote(lang === "ta" ? "இந்த கணினியில் தமிழ் குரல் இல்லை. Edge உலாவியில் முயற்சிக்கவும்." : "This computer has no voice to read the answer.");
    } catch (e) {
      setMsgs((m) => [...m.map((x) => (x.id === id ? { ...x, state: "failed" } : x)), { who: "bot", error: true, text: errorMessage(e) }]);
    } finally {
      busy.current = false;
      setTyping(false);
    }
  }

  return (
    <>
      <AnimatePresence>
        {!open && (
          <motion.button key="fab" onClick={() => setOpen(true)} aria-label="Open assistant"
            initial={{ opacity: 0, scale: 0.8 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.8 }}
            whileHover={{ y: -2 }} whileTap={{ scale: 0.96 }}
            className="fixed bottom-5 right-5 z-30 flex items-center gap-2 rounded-full bg-ink py-3 pl-4 pr-5 text-[14.5px] font-semibold text-white shadow-float">
            <MessagesSquare size={18} /> <span className="max-sm:hidden">Assistant</span>
          </motion.button>
        )}
      </AnimatePresence>
      <AnimatePresence>
        {open && (
          <motion.section key="panel" aria-label="Assistant" role="dialog"
            initial={{ opacity: 0, y: 24, scale: 0.96 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 16, scale: 0.97 }}
            transition={{ duration: 0.28, ease: EASE }} style={{ transformOrigin: "bottom right" }}
            className="fixed bottom-5 right-5 z-30 grid h-[min(640px,calc(100vh-40px))] w-[min(410px,calc(100vw-24px))] grid-rows-[auto_1fr_auto_auto] overflow-hidden rounded-2xl border border-rule bg-sheet shadow-float">
            <header className="flex items-center gap-3 border-b border-rule px-4 py-3.5">
              <span className="grid h-9 w-9 place-items-center rounded-lg bg-ink text-white"><MessagesSquare size={18} /></span>
              <div className="flex-1">
                <h2 className="text-[15.5px] font-semibold">Assistant</h2>
                <p className="flex items-center gap-1.5 text-[12.5px] text-muted" title={engine?.detail}>
                  <span className={`h-1.5 w-1.5 rounded-full ${engine?.mode === "llm" ? "bg-approve" : "bg-escalate"}`} />
                  {engine?.mode === "llm" ? `AI model: ${engine.model}${engine.search?.startsWith("semantic") ? ", semantic search" : ""}` : engine ? "Rule-based mode" : "Answers from your documents"}
                </p>
              </div>
              <div role="group" aria-label="Answer language" className="flex overflow-hidden rounded-lg border border-rule text-[12px] font-semibold">
                {[["en", "EN"], ["ta", "தமிழ்"]].map(([k, label]) => (
                  <button key={k} onClick={() => setLang(k)} aria-pressed={lang === k}
                    className={`px-2 py-1.5 transition-colors ${lang === k ? "bg-ink text-white" : "text-muted hover:text-ink"}`}>{label}</button>
                ))}
              </div>
              {canSpeak() && (
                <button onClick={toggleReadAloud} aria-pressed={readAloud} aria-label={readAloud ? "Stop reading answers aloud" : "Read answers aloud"}
                  title={readAloud ? "Reading answers aloud" : "Read answers aloud"}
                  className={`grid h-9 w-9 place-items-center rounded-lg transition-colors ${readAloud ? "bg-accent-soft text-accent" : "text-muted hover:bg-paper hover:text-ink"}`}>
                  {readAloud ? <Volume2 size={18} /> : <VolumeX size={18} />}
                </button>
              )}
              <button onClick={() => setOpen(false)} aria-label="Close assistant" className="grid h-9 w-9 place-items-center rounded-lg text-muted transition-colors hover:bg-paper hover:text-ink"><X size={19} /></button>
            </header>
            <div ref={log} className="flex flex-col gap-3 overflow-y-auto bg-subtle p-4" aria-live="polite">
              {msgs.map((m, i) => <Message key={m.id || i} m={m} onOpen={openDocument} />)}
              <AnimatePresence>
                {typing && engine?.mode === "llm" && (
                  <motion.p key="thinking" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="self-start px-1 text-[11.5px] text-muted">
                    Reading your documents…
                  </motion.p>
                )}
                {typing && (
                  <motion.div key="typing" initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
                    className="typing flex items-center gap-1.5 self-start rounded-2xl rounded-bl-md border border-rule bg-sheet px-3.5 py-3" aria-label="Assistant is typing">
                    <i /><i /><i />
                  </motion.div>
                )}
              </AnimatePresence>
            </div>
            <div className="flex flex-wrap gap-1.5 border-t border-rule bg-sheet px-3 pt-2.5">
              {chips.map((c) => (
                <button key={c} onClick={() => ask(c)} disabled={typing}
                  className="rounded-full border border-rule px-3 py-1 text-[12.5px] text-fg/80 transition-colors hover:border-accent/50 hover:text-accent disabled:opacity-50">{c}</button>
              ))}
            </div>
            <form onSubmit={(e) => { e.preventDefault(); ask(text); }} className="relative flex gap-2 bg-sheet p-3">
              <AnimatePresence>
                {(listening || voiceNote) && (
                  <motion.p key={listening ? "l" : voiceNote} role="status" initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
                    className={`absolute -top-7 left-3 right-3 truncate text-[12px] ${listening ? "text-accent" : "text-reject"}`}>
                    {listening ? TEXT[lang].listening : voiceNote}
                  </motion.p>
                )}
              </AnimatePresence>
              {canListen() && (
                <button type="button" onClick={toggleMic} disabled={typing} aria-pressed={listening}
                  aria-label={listening ? "Stop listening" : lang === "ta" ? "Speak in Tamil" : "Speak in English"}
                  title={lang === "ta" ? "தமிழில் பேசுங்கள்" : "Speak"}
                  className={`relative grid h-10 w-10 flex-none place-items-center rounded-lg border transition-colors disabled:opacity-40 ${listening ? "border-reject bg-[#FCEBEE] text-reject" : "border-rule text-muted hover:text-ink"}`}>
                  {listening && <motion.span className="absolute inset-0 rounded-lg border-2 border-reject" animate={{ scale: [1, 1.25], opacity: [0.8, 0] }} transition={{ duration: 1, repeat: Infinity }} />}
                  {listening ? <Square size={15} /> : <Mic size={18} />}
                </button>
              )}
              <input ref={input} value={text} onChange={(e) => setText(e.target.value)} className="field min-w-0 flex-1 !py-2" placeholder={TEXT[lang].placeholder} aria-label="Message" maxLength={500} lang={lang === "ta" ? "ta" : "en"} />
              <button aria-label="Send" disabled={!text.trim() || typing}
                className="grid h-10 w-10 flex-none place-items-center rounded-lg bg-accent text-white transition-[opacity,transform] active:scale-95 disabled:opacity-40"><ArrowUp size={18} /></button>
            </form>
          </motion.section>
        )}
      </AnimatePresence>
    </>
  );
}
