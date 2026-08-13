import * as Dialog from "@radix-ui/react-dialog";
import * as Tooltip from "@radix-ui/react-tooltip";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { Check, Copy, X } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import type { Priority } from "../types/api";

export function cn(...values: Array<string | false | null | undefined>): string {
  return values.filter(Boolean).join(" ");
}

export function SealMark({ compact = false }: { compact?: boolean }) {
  return (
    <div className={cn("seal-mark", compact && "seal-mark--compact")} aria-hidden="true">
      <span className="seal-mark__ring" />
      <span className="seal-mark__check"><Check size={compact ? 13 : 17} strokeWidth={2.4} /></span>
    </div>
  );
}

export function StatusDot({ tone = "neutral" }: { tone?: "success" | "warning" | "critical" | "info" | "neutral" }) {
  return <span className={`status-dot status-dot--${tone}`} aria-hidden="true" />;
}

export function Badge({ children, tone = "neutral", mono = false }: { children: ReactNode; tone?: "success" | "warning" | "critical" | "info" | "neutral"; mono?: boolean }) {
  return <span className={cn("badge", `badge--${tone}`, mono && "font-mono")}>{children}</span>;
}

export function PriorityBadge({ priority }: { priority: Priority }) {
  const tone = priority === "critical" ? "critical" : priority === "high" ? "warning" : priority === "medium" ? "info" : "neutral";
  return <Badge tone={tone}>{priority}</Badge>;
}

export function IconButton({ label, children, onClick, className }: { label: string; children: ReactNode; onClick?: () => void; className?: string }) {
  return (
    <Tooltip.Provider delayDuration={120}>
      <Tooltip.Root>
        <Tooltip.Trigger asChild>
          <button type="button" className={cn("icon-button", className)} onClick={onClick} aria-label={label}>{children}</button>
        </Tooltip.Trigger>
        <Tooltip.Portal><Tooltip.Content className="tooltip" sideOffset={7}>{label}<Tooltip.Arrow className="tooltip__arrow" /></Tooltip.Content></Tooltip.Portal>
      </Tooltip.Root>
    </Tooltip.Provider>
  );
}

export function CopyButton({ value, label = "Copy" }: { value: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  const copy = () => {
    void navigator.clipboard.writeText(value).then(() => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    });
  };
  return <IconButton label={copied ? "Copied" : label} onClick={copy}>{copied ? <Check size={16} /> : <Copy size={16} />}</IconButton>;
}

export function Panel({ children, className, as = "section" }: { children: ReactNode; className?: string; as?: "section" | "article" | "div" }) {
  const Component = as;
  return <Component className={cn("panel", className)}>{children}</Component>;
}

export function PageIntro({ eyebrow, title, description, actions }: { eyebrow: string; title: string; description: string; actions?: ReactNode }) {
  return (
    <header className="page-intro">
      <div>
        <p className="eyebrow">{eyebrow}</p>
        <h1>{title}</h1>
        <p className="page-intro__copy">{description}</p>
      </div>
      {actions && <div className="page-intro__actions">{actions}</div>}
    </header>
  );
}

export function MetricCard({ label, value, detail, tone = "neutral", icon, onClick }: { label: string; value: ReactNode; detail: string; tone?: "neutral" | "critical" | "warning" | "success" | "info"; icon?: ReactNode; onClick?: () => void }) {
  const content = (
    <>
      <div className={cn("metric-card__icon", `metric-card__icon--${tone}`)}>{icon}</div>
      <p className="metric-card__label">{label}</p>
      <div className="metric-card__value tabular">{value}</div>
      <p className="metric-card__detail">{detail}</p>
    </>
  );
  return onClick ? <button className={cn("metric-card", `metric-card--${tone}`)} onClick={onClick}>{content}</button> : <article className={cn("metric-card", `metric-card--${tone}`)}>{content}</article>;
}

export function AnimatedPage({ children, pageKey }: { children: ReactNode; pageKey: string }) {
  const reduceMotion = useReducedMotion();
  return (
    <motion.main
      id="main-content"
      key={pageKey}
      className="page"
      initial={reduceMotion ? false : { opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: reduceMotion ? 0 : 0.2, ease: [0.22, 1, 0.36, 1] }}
    >
      {children}
    </motion.main>
  );
}

export function Drawer({ open, onOpenChange, title, description, children }: { open: boolean; onOpenChange: (open: boolean) => void; title: string; description: string; children: ReactNode }) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <AnimatePresence>
        {open && (
          <Dialog.Portal forceMount>
            <Dialog.Overlay asChild forceMount><motion.div className="drawer-overlay" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} /></Dialog.Overlay>
            <Dialog.Content asChild forceMount>
              <motion.aside className="drawer" initial={{ x: "100%" }} animate={{ x: 0 }} exit={{ x: "100%" }} transition={{ duration: 0.24, ease: [0.22, 1, 0.36, 1] }}>
                <div className="drawer__header">
                  <div><Dialog.Title>{title}</Dialog.Title><Dialog.Description>{description}</Dialog.Description></div>
                  <Dialog.Close asChild><IconButton label="Close drawer"><X size={19} /></IconButton></Dialog.Close>
                </div>
                <div className="drawer__body">{children}</div>
              </motion.aside>
            </Dialog.Content>
          </Dialog.Portal>
        )}
      </AnimatePresence>
    </Dialog.Root>
  );
}

export function SegmentedTabs<T extends string>({ value, onChange, tabs, ariaLabel }: { value: T; onChange: (value: T) => void; tabs: Array<{ value: T; label: string; count?: number }>; ariaLabel: string }) {
  const layoutId = `tab-indicator-${ariaLabel.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
  return (
    <div className="segmented-tabs" role="tablist" aria-label={ariaLabel}>
      {tabs.map((tab) => (
        <button key={tab.value} type="button" role="tab" aria-selected={tab.value === value} className={cn("segmented-tabs__tab", tab.value === value && "is-active")} onClick={() => onChange(tab.value)}>
          {tab.value === value && <motion.span className="segmented-tabs__indicator" layoutId={layoutId} transition={{ type: "spring", stiffness: 420, damping: 34 }} />}
          <span className="segmented-tabs__label">{tab.label}</span>{tab.count !== undefined && <span className="segmented-tabs__count">{tab.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function SkeletonPage() {
  return <div className="skeleton-page" aria-label="Loading reconciliation" aria-live="polite"><div className="skeleton skeleton--title" /><div className="skeleton-grid">{Array.from({ length: 6 }).map((_, index) => <div key={index} className="skeleton skeleton--card" />)}</div></div>;
}

export function CountUp({ value, formatter = (v) => String(Math.round(v)) }: { value: number; formatter?: (value: number) => string }) {
  const [display, setDisplay] = useState(value);
  const reduceMotion = useReducedMotion();
  useEffect(() => {
    if (reduceMotion) {
      const frame = requestAnimationFrame(() => setDisplay(value));
      return () => cancelAnimationFrame(frame);
    }
    const start = performance.now();
    const from = display;
    const duration = 650;
    let frame = 0;
    const tick = (now: number) => {
      const progress = Math.min((now - start) / duration, 1);
      const eased = 1 - Math.pow(1 - progress, 3);
      setDisplay(from + (value - from) * eased);
      if (progress < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
    // display intentionally captures the number visible when the new value arrives.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value, reduceMotion]);
  return <>{formatter(display)}</>;
}
