import { useRef } from "react";
import type { KeyboardEvent, ReactNode } from "react";

export type Tab = "holdings" | "savings" | "dashboard" | "screener" | "candidate";

export const TABS: { id: Tab; label: string; short: string; icon: ReactNode }[] = [
  {
    id: "holdings",
    label: "My portfolio",
    short: "Portfolio",
    icon: (
      <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
        <circle cx="10" cy="10" r="7" stroke="currentColor" strokeWidth="1.5" />
        <path d="M10 3v7l5 4.5" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" />
      </svg>
    ),
  },
  {
    id: "savings",
    label: "Savings funds",
    short: "Savings",
    icon: (
      <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
        <path d="M3 8.5L10 4l7 4.5M4.5 9v6.5M8.5 9v6.5M11.5 9v6.5M15.5 9v6.5M3 17h14" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    ),
  },
  {
    id: "dashboard",
    label: "Analysis",
    short: "Analysis",
    icon: (
      <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
        <path d="M2.5 11h3l2-5 3.5 9 2-4h4.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    ),
  },
  {
    id: "screener",
    label: "Find a stock",
    short: "Find",
    icon: (
      <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
        <circle cx="8.5" cy="8.5" r="5" stroke="currentColor" strokeWidth="1.5" />
        <path d="M12.5 12.5L17 17" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
      </svg>
    ),
  },
  {
    id: "candidate",
    label: "Test a stock",
    short: "Test",
    icon: (
      <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
        <path d="M8 2.5v5.2L3.6 15a1.6 1.6 0 001.4 2.5h10a1.6 1.6 0 001.4-2.5L12 7.7V2.5M6.8 2.5h6.4M5.5 12h9" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    ),
  },
];

interface Props {
  active: Tab;
  onChange: (tab: Tab) => void;
  /** "bar" sits in the header (tablet and up); "dock" is the phone's bottom navigation. */
  variant: "bar" | "dock";
}

/**
 * The app's five sections. Every tab is always visible: a segmented bar in the
 * header from 768px up, a fixed bottom dock below that. Arrow keys move between
 * tabs (WAI-ARIA tabs pattern).
 */
export default function AppNav({ active, onChange, variant }: Props) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);

  function onKeyDown(e: KeyboardEvent<HTMLButtonElement>, index: number) {
    const last = TABS.length - 1;
    const next =
      e.key === "ArrowRight" ? (index === last ? 0 : index + 1)
      : e.key === "ArrowLeft" ? (index === 0 ? last : index - 1)
      : e.key === "Home" ? 0
      : e.key === "End" ? last
      : null;
    if (next == null) return;
    e.preventDefault();
    onChange(TABS[next].id);
    refs.current[next]?.focus();
  }

  if (variant === "dock") {
    return (
      <nav
        aria-label="Sections"
        className="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-surface-0/95 pb-[env(safe-area-inset-bottom)] backdrop-blur md:hidden"
      >
        <div role="tablist" aria-label="Sections" className="grid grid-cols-5">
          {TABS.map((tab, i) => {
            const selected = tab.id === active;
            return (
              <button
                key={tab.id}
                ref={(el) => { refs.current[i] = el; }}
                role="tab"
                id={`tab-dock-${tab.id}`}
                aria-selected={selected}
                aria-controls="tab-panel"
                tabIndex={selected ? 0 : -1}
                onClick={() => onChange(tab.id)}
                onKeyDown={(e) => onKeyDown(e, i)}
                className={`relative flex min-h-[56px] flex-col items-center justify-center gap-1 text-[11px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent ${
                  selected ? "text-ink-1" : "text-ink-3 active:text-ink-2"
                }`}
              >
                {selected && <span aria-hidden="true" className="absolute inset-x-6 top-0 h-0.5 rounded-b bg-accent" />}
                <span className={`h-5 w-5 ${selected ? "text-accent" : ""}`}>{tab.icon}</span>
                {tab.short}
              </button>
            );
          })}
        </div>
      </nav>
    );
  }

  return (
    <nav aria-label="Sections" className="hidden md:block">
      <div role="tablist" aria-label="Sections" className="flex items-center gap-1 rounded-xl border border-line bg-surface-1 p-1">
        {TABS.map((tab, i) => {
          const selected = tab.id === active;
          return (
            <button
              key={tab.id}
              ref={(el) => { refs.current[i] = el; }}
              role="tab"
              id={`tab-bar-${tab.id}`}
              aria-selected={selected}
              aria-controls="tab-panel"
              tabIndex={selected ? 0 : -1}
              onClick={() => onChange(tab.id)}
              onKeyDown={(e) => onKeyDown(e, i)}
              className={`flex items-center gap-2 whitespace-nowrap rounded-lg px-3 py-1.5 text-[13px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent lg:px-4 ${
                selected ? "bg-surface-3 text-ink-1" : "text-ink-3 hover:text-ink-2"
              }`}
            >
              <span className={`hidden h-4 w-4 lg:block ${selected ? "text-accent" : ""}`}>{tab.icon}</span>
              {tab.label}
            </button>
          );
        })}
      </div>
    </nav>
  );
}
