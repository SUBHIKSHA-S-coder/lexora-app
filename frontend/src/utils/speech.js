/**
 * Voice for the assistant, using the browser's own speech features (no extra packages):
 *  - listen(): speech to text (Chrome and Edge; the browser's speech service does the recognition)
 *  - speak():  text to speech with a voice for the chosen language, if the computer has one
 * Languages: "en" -> English (India), "ta" -> Tamil (India).
 */
const LOCALE = { en: "en-IN", ta: "ta-IN" };

const Recognition = typeof window !== "undefined" ? window.SpeechRecognition || window.webkitSpeechRecognition : null;

export const canListen = () => !!Recognition;
export const canSpeak = () => typeof window !== "undefined" && "speechSynthesis" in window;

/** Start listening. Calls onText(text, final) as words arrive; returns a function that stops listening. */
export function listen(lang, { onText, onEnd, onError }) {
  if (!Recognition) { onError?.("Voice input works in Chrome or Edge."); return () => {}; }
  const r = new Recognition();
  r.lang = LOCALE[lang] || "en-IN";
  r.interimResults = true;
  r.maxAlternatives = 1;
  r.continuous = false;
  r.onresult = (e) => {
    let text = "", final = false;
    for (let i = e.resultIndex; i < e.results.length; i++) {
      text += e.results[i][0].transcript;
      final = final || e.results[i].isFinal;
    }
    onText?.(text.trim(), final);
  };
  r.onerror = (e) => {
    const msg = { "not-allowed": "Allow the microphone for this site to use voice.", "no-speech": "No speech was heard. Try again.",
                  network: "Voice input needs an internet connection in this browser.", "language-not-supported": "This browser cannot recognise that language." }[e.error];
    onError?.(msg || "Voice input stopped.");
  };
  r.onend = () => onEnd?.();
  try { r.start(); } catch { onError?.("Voice input could not start."); }
  return () => { try { r.stop(); } catch { /* already stopped */ } };
}

function voiceFor(lang) {
  const want = LOCALE[lang] || "en-IN";
  const voices = window.speechSynthesis.getVoices();
  return voices.find((v) => v.lang === want) || voices.find((v) => v.lang?.startsWith(want.slice(0, 2))) || null;
}

/** Read text aloud. Returns false when the computer has no voice for the language. */
export function speak(text, lang) {
  if (!canSpeak()) return false;
  const voice = voiceFor(lang);
  if (!voice && lang === "ta") return false;
  window.speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(String(text).replace(/•/g, "").replace(/\s*\n\s*/g, ". "));
  u.lang = LOCALE[lang] || "en-IN";
  if (voice) u.voice = voice;
  u.rate = 1;
  window.speechSynthesis.speak(u);
  return true;
}

export function stopSpeaking() {
  if (canSpeak()) window.speechSynthesis.cancel();
}

// some browsers load their voice list a moment after the page
if (canSpeak()) window.speechSynthesis.getVoices();
