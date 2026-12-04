import { ReactNode, useState } from "react";
import { AuthUser, logout } from "../api";
import Brand from "../Brand";
import { CalendarIcon, ChartIcon, HomeIcon, MenuIcon, MicIcon, SupportIcon } from "./Icons";
import ThemeSwitcher from "./ThemeSwitcher";

type SidebarLayoutProps = {
  activePage: "receptionist" | "dashboard";
  user: AuthUser | null;
  csrfToken: string;
  headerRight?: ReactNode;
  children: ReactNode;
};

const NAV_ITEMS = [
  { id: "receptionist", label: "Voice Receptionist", href: "/demo", Icon: MicIcon },
  { id: "appointments", label: "Appointments", href: "/demo#appointments", Icon: CalendarIcon },
  { id: "support", label: "Support Queue", href: "/demo#support", Icon: SupportIcon },
  { id: "dashboard", label: "Analytics & Overview", href: "/dashboard", Icon: ChartIcon },
  { id: "home", label: "Home", href: "/", Icon: HomeIcon },
];

export default function SidebarLayout({
  activePage,
  user,
  csrfToken,
  headerRight,
  children,
}: SidebarLayoutProps) {
  const [collapsed, setCollapsed] = useState(true);
  const [hovered, setHovered] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const isVisuallyCollapsed = collapsed && !hovered;

  const handleSignOut = () => {
    if (!csrfToken) return;
    void logout(csrfToken).then(() => window.location.assign("/"));
  };

  return (
    <div className={"workspace-frame" + (isVisuallyCollapsed ? " sidebar-collapsed" : "")}>
      {mobileOpen && (
        <div
          className="sidebar-backdrop"
          onClick={() => setMobileOpen(false)}
          aria-hidden="true"
        />
      )}

      <aside
        className={"sidebar" + (mobileOpen ? " open" : "") + (collapsed && hovered ? " sidebar-hover-expanded" : "")}
        aria-label="Workspace sidebar"
        onMouseEnter={() => {
          if (collapsed) setHovered(true);
        }}
        onMouseLeave={() => setHovered(false)}
      >
        <div className="sidebar-top">
          <div className="sidebar-brand">
            <Brand />
          </div>
          <button
            type="button"
            className="sidebar-toggle"
            onClick={() => {
              setCollapsed((value) => !value);
              setHovered(false);
            }}
            aria-label={collapsed ? "Pin sidebar open" : "Collapse sidebar"}
            title={collapsed ? "Pin sidebar open" : "Collapse sidebar"}
          >
            {collapsed ? "»" : "«"}
          </button>
        </div>

        <nav className="sidebar-nav" aria-label="Primary navigation">
          {NAV_ITEMS.map((item) => {
            const isActive =
              (item.id === "receptionist" && activePage === "receptionist") ||
              (item.id === "dashboard" && activePage === "dashboard");
            return (
              <a
                key={item.id}
                href={item.href}
                className={"sidebar-link" + (isActive ? " active" : "")}
                aria-current={isActive ? "page" : undefined}
                onClick={() => setMobileOpen(false)}
                title={item.label}
              >
                <span className="sidebar-link-icon" aria-hidden="true"><item.Icon /></span>
                <span className="sidebar-link-label">{item.label}</span>
              </a>
            );
          })}
        </nav>

        <div className="sidebar-bottom">
          <div className="sidebar-theme-box">
            <ThemeSwitcher compact={isVisuallyCollapsed} />
          </div>

          <div className="sidebar-account">
            {user ? (
              <>
                <div className="sidebar-user">
                  <span className="user-avatar" aria-hidden="true">
                    {(user.name || user.email).slice(0, 1).toUpperCase()}
                  </span>
                  <div className="sidebar-user-meta">
                    <strong>{user.name || "Signed in"}</strong>
                    <small>{user.email}</small>
                  </div>
                </div>
                <button
                  type="button"
                  className="sidebar-signout"
                  onClick={handleSignOut}
                  disabled={!csrfToken}
                  title="Sign out"
                >
                  <span>Sign out</span>
                </button>
              </>
            ) : (
              <a className="sidebar-signin-link" href="/signin">
                Sign in to account
              </a>
            )}
          </div>
        </div>
      </aside>

      <div className="workspace-main">
        <header className="workspace-mobile-bar">
          <button
            type="button"
            className="mobile-menu-button"
            onClick={() => setMobileOpen(true)}
            aria-label="Open navigation menu"
          >
            <MenuIcon />
            <span>Menu</span>
          </button>
          <Brand />
          <div className="mobile-bar-right">{headerRight}</div>
        </header>
        {children}
      </div>
    </div>
  );
}
