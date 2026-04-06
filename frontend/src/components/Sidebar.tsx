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
          rounded-xl border border-[#2D3D59] bg-[#1A2434] text-[#8BA5CC]
          shadow-panel transition-all duration-300 ease-in-out
          hover:bg-[#243044] hover:text-ink
          ${isOpen ? "left-[270px]" : "left-4"}
        `}
        aria-label={isOpen ? "Close sidebar" : "Open sidebar"}
      >
        {isOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
      </button>

      {/* Sidebar panel — always fixed, slides in/out */}
      <aside
        id="sidebar"
        className={`
          fixed left-0 top-0 z-50 flex h-full w-[260px] flex-col
          border-r border-[#23324B] bg-[#0F1823]
          transition-transform duration-300 ease-in-out
          ${isOpen ? "translate-x-0" : "-translate-x-full"}
        `}
      >
        {/* Brand */}
        <div className="px-6 pb-2 pt-6">
          <h2 className="text-xl font-bold">
            <span className="text-ink">NexFlow</span>{" "}
            <span className="bg-gradient-to-r from-[#5AA6FF] to-[#57D0B1] bg-clip-text text-transparent">
              AI
            </span>
          </h2>
          <p className="mt-0.5 text-xs text-mist">Supply Chain Automation</p>
          <div className="mt-2 flex items-center gap-2 text-xs text-mist">
            <span className="inline-block h-2 w-2 rounded-full bg-[#5AA6FF]" />
            Nippon Paint — POC Instance
          </div>
        </div>

        {/* Divider */}
        <div className="mx-4 my-3 h-px bg-[#23324B]" />

        {/* Navigation */}
        <nav className="flex-1 overflow-y-auto px-3">
          {NAV_ITEMS.map((group) => (
            <div key={group.category} className="mb-4">
              <p className="mb-2 px-3 text-[11px] font-semibold uppercase tracking-widest text-[#5A6B82]">
                {group.category}
              </p>
              <ul className="space-y-0.5">
                {group.items.map((item) => {
                  const Icon = item.icon;
                  return (
                    <li key={item.label}>
                      <button
                        className={`group flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-all duration-200 ${
                          item.active
                            ? "bg-[#1A2D44] text-ink shadow-sm"
                            : "text-[#8BA5CC] hover:bg-[#151E2D] hover:text-ink"
                        }`}
                      >
                        <Icon
                          className={`h-[18px] w-[18px] shrink-0 ${
                            item.active ? "text-[#5AA6FF]" : "text-[#5A6B82] group-hover:text-[#8BA5CC]"
                          }`}
                        />
                        <span className="flex-1 text-left">{item.label}</span>
                        {item.badge !== null && (
                          <span
                            className={`inline-flex h-5 min-w-[20px] items-center justify-center rounded-full px-1.5 text-[11px] font-bold ${
                              item.active
                                ? "bg-[#E85D3A] text-white"
                                : "bg-[#E85D3A]/90 text-white"
                            }`}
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
        <div className="border-t border-[#23324B] px-5 py-4">
          <div className="flex items-center gap-2 text-xs text-mist">
            <span className="inline-block h-2 w-2 rounded-full bg-[#57D0B1]" />
            AI Processing Engine — Active
          </div>
          {/* Progress bar */}
          <div className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-[#1A2434]">
            <div
              className="h-full rounded-full bg-gradient-to-r from-[#5AA6FF] to-[#57D0B1]"
              style={{ width: "72%" }}
            />
          </div>
          <p className="mt-1.5 text-[11px] text-[#5A6B82]">
            China Ops · 1,247 docs processed today
          </p>
        </div>
      </aside>
    </>
  );
}
