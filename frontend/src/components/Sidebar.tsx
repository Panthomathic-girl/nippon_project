import {
  LayoutDashboard,
  FileText,
  ShoppingCart,
  Receipt,
  Bot,
  AlertTriangle,
  GitCompare,
  Calculator,
  Shield,
  Menu,
  X,
} from "lucide-react";

interface SidebarProps {
  isOpen: boolean;
  onToggle: () => void;
}

const NAV_ITEMS = [
  {
    category: "PLATFORM",
    items: [
      { label: "Dashboard", icon: LayoutDashboard, badge: null, active: false },
      { label: "Document Processing", icon: FileText, badge: 12, active: true },
      { label: "Order Management", icon: ShoppingCart, badge: null, active: false },
      { label: "Invoice Management", icon: Receipt, badge: 3, active: false },
    ],
  },
  {
    category: "INTELLIGENCE",
    items: [
      { label: "AI Agents", icon: Bot, badge: null, active: false },
      { label: "Exception Alerts", icon: AlertTriangle, badge: 5, active: false },
    ],
  },
  {
    category: "ANALYSIS",
    items: [
      { label: "vs. Elemica iFlow", icon: GitCompare, badge: null, active: false },
      { label: "ROI Calculator", icon: Calculator, badge: null, active: false },
      { label: "Governance", icon: Shield, badge: null, active: false },
    ],
  },
];

export function Sidebar({ isOpen, onToggle }: SidebarProps) {
  return (
    <>
      {/* Hamburger toggle button — always visible */}
      <button
        id="sidebar-hamburger"
        onClick={onToggle}
        className={`
          fixed top-5 z-[60] flex h-10 w-10 items-center justify-center
          rounded-xl border border-white/[0.06] bg-panel/90 text-mist
          backdrop-blur-md shadow-card transition-all duration-300 ease-in-out
          hover:bg-panel2 hover:text-ink hover:shadow-glow
          ${isOpen ? "left-[270px]" : "left-4"}
        `}
        aria-label={isOpen ? "Close sidebar" : "Open sidebar"}
      >
        {isOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
      </button>

      {/* Sidebar panel */}
      <aside
        id="sidebar"
        className={`
          fixed left-0 top-0 z-50 flex h-full w-[260px] flex-col
          border-r border-white/[0.06] bg-[#0A1021]/95 backdrop-blur-xl
          transition-transform duration-300 ease-in-out
          ${isOpen ? "translate-x-0" : "-translate-x-full"}
        `}
      >
        {/* Brand */}
        <div className="px-6 pb-2 pt-6">
          <h2 className="text-xl font-bold tracking-tight">
            <span className="text-ink">NexFlow</span>{" "}
            <span className="gradient-text font-extrabold">AI</span>
          </h2>
          <p className="mt-1 text-xs font-medium text-mist/70">Supply Chain Automation</p>
          <div className="mt-3 flex items-center gap-2 text-xs text-mist/60">
            <span className="status-dot inline-block h-2 w-2 rounded-full bg-accent" />
            Nippon Paint — POC Instance
          </div>
        </div>

        {/* Divider */}
        <div className="mx-5 my-4 h-px bg-gradient-to-r from-transparent via-white/[0.06] to-transparent" />

        {/* Navigation */}
        <nav className="flex-1 overflow-y-auto px-3">
          {NAV_ITEMS.map((group) => (
            <div key={group.category} className="mb-5">
              <p className="mb-2.5 px-3 text-[10px] font-bold uppercase tracking-[0.2em] text-mist/40">
                {group.category}
              </p>
              <ul className="space-y-1">
                {group.items.map((item) => {
                  const Icon = item.icon;
                  return (
                    <li key={item.label}>
                      <button
                        className={`group flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-[13px] font-medium transition-all duration-200 ${
                          item.active
                            ? "bg-accent/10 text-ink shadow-sm border border-accent/10"
                            : "text-mist/70 hover:bg-white/[0.03] hover:text-ink border border-transparent"
                        }`}
                      >
                        <Icon
                          className={`h-[18px] w-[18px] shrink-0 ${
                            item.active ? "text-accent" : "text-mist/40 group-hover:text-mist/70"
                          }`}
                        />
                        <span className="flex-1 text-left">{item.label}</span>
                        {item.badge !== null && (
                          <span
                            className="inline-flex h-5 min-w-[20px] items-center justify-center rounded-full px-1.5 text-[10px] font-bold bg-danger/90 text-white"
                          >
                            {item.badge}
                          </span>
                        )}
                      </button>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </nav>

        {/* Bottom status */}
        <div className="border-t border-white/[0.06] px-5 py-4">
          <div className="flex items-center gap-2 text-xs text-mist/60">
            <span className="status-dot inline-block h-2 w-2 rounded-full bg-mint" />
            AI Processing Engine — Active
          </div>
          {/* Progress bar */}
          <div className="mt-3 h-1 w-full overflow-hidden rounded-full bg-white/[0.04]">
            <div
              className="h-full rounded-full bg-gradient-to-r from-accent to-mint transition-all duration-1000"
              style={{ width: "72%" }}
            />
          </div>
          <p className="mt-2 text-[10px] font-medium text-mist/40">
            China Ops · 1,247 docs processed today
          </p>
        </div>
      </aside>
    </>
  );
}
