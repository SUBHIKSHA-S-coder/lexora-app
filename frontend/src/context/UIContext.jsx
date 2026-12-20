import { AnimatePresence, motion } from "framer-motion";
import { createContext, useCallback, useContext, useMemo, useState } from "react";
import DocumentDrawer from "../components/DocumentDrawer";
import { EASE } from "../components/motion";
import Stamp from "../components/Stamp";

// App-wide UI: toasts, the document drawer (openable from anywhere) and the assistant panel.
const UIContext = createContext(null);

export function UIProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const [drawerId, setDrawerId] = useState(null);
  const [chatOpen, setChatOpen] = useState(false);

  const toast = useCallback((text, status) => {
    const id = Math.random().toString(36).slice(2);
    setToasts((t) => [...t.slice(-2), { id, text, status }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 4000);
  }, []);

  const closeDrawer = useCallback(() => setDrawerId(null), []);
  const value = useMemo(() => ({ toast, openDocument: setDrawerId, chatOpen, setChatOpen }), [toast, chatOpen]);

  return (
    <UIContext.Provider value={value}>
      {children}
      <DocumentDrawer id={drawerId} onClose={closeDrawer} toast={toast} />
      <div className="pointer-events-none fixed bottom-6 left-1/2 z-[60] grid w-[min(440px,calc(100vw-24px))] -translate-x-1/2 gap-2" aria-live="polite">
        <AnimatePresence initial={false}>
          {toasts.map((t) => (
            <motion.div key={t.id} layout initial={{ opacity: 0, y: 16, scale: 0.96 }} animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: 8, scale: 0.96 }} transition={{ duration: 0.25, ease: EASE }}
              className="pointer-events-auto flex items-center gap-3 rounded-xl bg-ink px-4 py-3 text-sm text-white shadow-float">
              {t.status && <Stamp status={t.status} size="xs" />}
              <span>{t.text}</span>
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </UIContext.Provider>
  );
}

export const useUI = () => useContext(UIContext);
