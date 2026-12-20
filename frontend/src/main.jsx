import { MotionConfig } from "framer-motion";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { AuthProvider } from "./context/AuthContext";
import "./index.css";
import { applyTheme } from "./utils/theme";

applyTheme();   // before the first paint, so a dark-theme user never sees a white flash

createRoot(document.getElementById("root")).render(
  <StrictMode>
    {/* reducedMotion="user": people who ask their OS for less motion get instant transitions */}
    <MotionConfig reducedMotion="user">
      <BrowserRouter>
        <AuthProvider>
          <App />
        </AuthProvider>
      </BrowserRouter>
    </MotionConfig>
  </StrictMode>
);
