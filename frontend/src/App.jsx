import { AnimatePresence } from "framer-motion";
import { Suspense, lazy } from "react";
import { Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";
import Chatbot from "./components/Chatbot";
import { LogoMark } from "./components/Logo";
import { Page, Spinner } from "./components/motion";
import Navbar from "./components/Navbar";
import Sidebar from "./components/Sidebar";
import { useAuth } from "./context/AuthContext";
import { UIProvider } from "./context/UIContext";
import AuthPage, { homeFor } from "./pages/Auth";

// Each page is its own chunk, downloaded when it is first opened: the sign-in page no longer waits for the
// charts, the board and the settings screens. Sign-in stays in the main bundle because it is the usual first page.
const Activity = lazy(() => import("./pages/Activity"));
const AdminDashboard = lazy(() => import("./pages/AdminDashboard"));
const Documents = lazy(() => import("./pages/Documents"));
const EmployeeDashboard = lazy(() => import("./pages/EmployeeDashboard"));
const ForgotPassword = lazy(() => import("./pages/ForgotPassword"));
const Home = lazy(() => import("./pages/Home"));
const Notifications = lazy(() => import("./pages/Notifications"));
const Reports = lazy(() => import("./pages/Reports"));
const ResetPassword = lazy(() => import("./pages/ResetPassword"));
const Settings = lazy(() => import("./pages/Settings"));
const Workflow = lazy(() => import("./pages/Workflow"));

function Layout() {
  const location = useLocation();
  return (
    <UIProvider>
      <div className="min-h-full lg:grid lg:grid-cols-[248px_1fr]">
        <Sidebar />
        <main className="min-w-0 px-4 pb-28 pt-4 sm:px-8 lg:pt-6">
          <Navbar />
          <AnimatePresence mode="wait" initial={false}>
            <Page key={location.pathname}><Suspense fallback={<PageLoading />}><Outlet /></Suspense></Page>
          </AnimatePresence>
        </main>
      </div>
      <Chatbot />
    </UIProvider>
  );
}

function PageLoading() {
  return <div className="grid min-h-[40vh] place-items-center text-muted"><Spinner size={18} /></div>;
}

function Splash() {
  return (
    <div className="grid h-full place-items-center bg-paper">
      <div className="flex flex-col items-center gap-4 text-muted"><LogoMark size={40} /><Spinner size={18} /></div>
    </div>
  );
}

/** Signed-in users only; `admin` additionally requires the administrator role. */
function Protected({ admin = false }) {
  const { user, loading, isAdmin } = useAuth();
  const { pathname } = useLocation();
  if (loading) return <Splash />;
  if (!user) return <Navigate to="/login" replace state={{ from: pathname }} />;
  if (admin && !isAdmin) return <Navigate to={homeFor(user)} replace />;
  return <Outlet />;
}

/** "/" is the public homepage; signed-in users go straight to their dashboard from /app. */
function RoleHome() {
  const { user } = useAuth();
  return <Navigate to={homeFor(user)} replace />;
}

export default function App() {
  const { loading } = useAuth();
  if (loading) return <Splash />;
  return (
    <Suspense fallback={<Splash />}>
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/login" element={<AuthPage mode="login" />} />
      <Route path="/signup" element={<AuthPage mode="signup" />} />
      <Route path="/admin/login" element={<Navigate to="/login" replace />} />
      <Route path="/forgot-password" element={<ForgotPassword />} />
      <Route path="/reset-password" element={<ResetPassword />} />
      <Route element={<Protected />}>
        <Route element={<Layout />}>
          <Route path="/app" element={<RoleHome />} />
          <Route path="/me" element={<EmployeeDashboard />} />
          <Route path="/documents" element={<Documents />} />
          <Route path="/workflow" element={<Workflow />} />
          <Route path="/reports" element={<Reports />} />
          <Route path="/notifications" element={<Notifications />} />
          <Route path="/settings" element={<Settings />} />
          <Route element={<Protected admin />}>
            <Route path="/admin" element={<AdminDashboard />} />
            <Route path="/activity" element={<Activity />} />
          </Route>
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
    </Suspense>
  );
}
