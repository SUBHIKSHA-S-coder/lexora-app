import { motion } from "framer-motion";
import { Activity, BarChart3, Bell, FileText, KanbanSquare, LayoutDashboard, LogOut, MessagesSquare, Settings } from "lucide-react";
import { NavLink, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { useUI } from "../context/UIContext";
import { roleLabel } from "../utils/format";
import { LogoMark } from "./Logo";

export function navLinks(isAdmin, isReviewer = isAdmin) {
  return [
    { to: isAdmin ? "/admin" : "/me", icon: LayoutDashboard, label: "Dashboard" },
    { to: "/documents", icon: FileText, label: "Documents" },
    { to: "/workflow", icon: KanbanSquare, label: isReviewer ? "Workflow & approvals" : "Workflow" },
    { to: "/reports", icon: BarChart3, label: isAdmin ? "Reports" : "Processing history" },
    { to: "/notifications", icon: Bell, label: "Notifications" },
    isAdmin && { to: "/activity", icon: Activity, label: "Activity log" },
    { to: "/settings", icon: Settings, label: isAdmin ? "Administration" : "Settings" },
  ].filter(Boolean);
}

const initials = (n = "") => n.split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]).join("").toUpperCase();

export default function Sidebar() {
  const { user, isAdmin, isReviewer, logout } = useAuth();
  const { setChatOpen } = useUI();
  const navigate = useNavigate();
  const links = navLinks(isAdmin, isReviewer);
  async function signOut() {
    await logout();
    navigate("/login", { replace: true });
  }

  return (
    <nav aria-label="Main"
      className="sticky top-0 z-30 flex items-center gap-1 overflow-x-auto bg-ink px-3 py-2.5 text-[#B9C4DA] lg:h-screen lg:flex-col lg:items-stretch lg:gap-0.5 lg:overflow-visible lg:px-4 lg:py-6">
      <div className="flex items-center gap-2.5 px-1 lg:px-2 lg:pb-8">
        <LogoMark size={30} inverted />
        <span className="hidden font-display text-[19px] font-bold tracking-[-0.02em] text-white lg:inline">Lexora</span>
      </div>
      <p className="hidden px-3 pb-2 text-[11.5px] font-semibold text-white/40 lg:block">{isAdmin ? "Administration" : "Workspace"}</p>
      {links.map(({ to, icon: Icon, label }) => (
        <NavLink key={to} to={to} className="relative block">
          {({ isActive }) => (
            <span className={`relative flex items-center gap-3 whitespace-nowrap rounded-lg px-3 py-2.5 text-[14.5px] font-medium transition-colors duration-200 ${
              isActive ? "text-white" : "hover:bg-white/[.06] hover:text-white"}`}>
              {isActive && (
                <motion.span layoutId="nav-active" className="absolute inset-0 rounded-lg bg-white/[.1] ring-1 ring-white/10"
                  transition={{ type: "spring", stiffness: 500, damping: 40 }} />
              )}
              {isActive && <motion.span layoutId="nav-bar" className="absolute -left-4 top-2 bottom-2 hidden w-[3px] rounded-r bg-[#8FB0FF] lg:block" />}
              <Icon size={18} strokeWidth={1.8} className="relative" />
              <span className="relative">{label}</span>
            </span>
          )}
        </NavLink>
      ))}
      <button onClick={() => setChatOpen(true)}
        className="flex items-center gap-3 whitespace-nowrap rounded-lg px-3 py-2.5 text-[14.5px] font-medium transition-colors hover:bg-white/[.06] hover:text-white">
        <MessagesSquare size={18} strokeWidth={1.8} /> Assistant
      </button>

      <div className="ml-auto hidden lg:ml-0 lg:mt-auto lg:block">
        <div className="flex items-center gap-3 rounded-lg border border-white/10 px-3 py-2.5">
          <span className="grid h-9 w-9 flex-none place-items-center rounded-full bg-white/10 text-[13px] font-semibold text-white">{initials(user?.name)}</span>
          <span className="min-w-0 text-[13px]">
            <span className="block truncate font-semibold text-white">{user?.name}</span>
            <span className="block truncate text-white/50">{roleLabel(user?.role)}{user?.department ? `, ${user.department.name}` : ""}</span>
          </span>
        </div>
        <button onClick={signOut} className="mt-2 flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-[14px] transition-colors hover:bg-white/[.06] hover:text-white">
          <LogOut size={17} /> Sign out
        </button>
      </div>
      <button onClick={signOut} aria-label="Sign out" className="ml-auto flex-none rounded-lg p-2.5 hover:bg-white/10 lg:hidden">
        <LogOut size={18} />
      </button>
    </nav>
  );
}
