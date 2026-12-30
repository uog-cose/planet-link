import { useEffect, useId, useMemo, useRef, useState } from "react";
import type { CSSProperties } from "react";
import { createPortal } from "react-dom";
import { Check, ChevronDown, Search, X } from "lucide-react";

export interface SearchableOption {
  value: string;
  label: string;
  hint?: string;
}

interface Props {
  options: SearchableOption[];
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  searchPlaceholder?: string;
  ariaLabel: string;
  disabled?: boolean;
  clearable?: boolean;
  loading?: boolean;
}

export function SearchableSelect({
  options,
  value,
  onChange,
  placeholder = "Select…",
  searchPlaceholder = "Search…",
  ariaLabel,
  disabled = false,
  clearable = false,
  loading = false,
}: Props) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [rect, setRect] = useState<DOMRect | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const listId = useId();

  const selected = useMemo(
    () => options.find((option) => option.value === value) || null,
    [options, value],
  );

  const filtered = useMemo(() => {
    const term = query.trim().toLowerCase();
    if (!term) return options;
    return options.filter((option) =>
      `${option.label} ${option.hint || ""}`.toLowerCase().includes(term),
    );
  }, [options, query]);

  const place = () => {
    if (!triggerRef.current) return;
    setRect(triggerRef.current.getBoundingClientRect());
  };

  const openMenu = () => {
    if (disabled) return;
    place();
    setQuery("");
    setOpen(true);
  };

  useEffect(() => {
    if (!open) return;
    const onPointer = (event: MouseEvent) => {
      const target = event.target as Node;
      const root = triggerRef.current?.parentElement;
      if (root?.contains(target)) return;
      if (menuRef.current?.contains(target)) return;
      setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    const onMove = () => place();
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    window.addEventListener("resize", onMove);
    window.addEventListener("scroll", onMove, true);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
      window.removeEventListener("resize", onMove);
      window.removeEventListener("scroll", onMove, true);
    };
  }, [open]);

  useEffect(() => {
    if (disabled) setOpen(false);
  }, [disabled]);

  const panelStyle = (() => {
    if (!rect) return undefined;
    const width = Math.max(rect.width, 240);
    const left = Math.min(rect.left, window.innerWidth - width - 12);
    const openUp = rect.bottom + 290 > window.innerHeight && rect.top > 300;
    return {
      left: Math.max(12, left),
      width,
      top: openUp ? Math.max(12, rect.top - 286) : rect.bottom + 6,
    } as CSSProperties;
  })();

  const choose = (next: string) => {
    onChange(next);
    setOpen(false);
    setQuery("");
  };

  const showClear = clearable && Boolean(value) && !disabled;

  return (
    <>
      <div className={`behaviour-select ${showClear ? "has-clear" : ""}`}>
        <button
          ref={triggerRef}
          type="button"
          className={`behaviour-select-trigger ${open ? "open" : ""}`}
          aria-label={ariaLabel}
          aria-haspopup="listbox"
          aria-expanded={open}
          aria-controls={open ? listId : undefined}
          disabled={disabled}
          onClick={() => (open ? setOpen(false) : openMenu())}
        >
          <span
            className={
              selected ? "behaviour-select-value" : "behaviour-select-placeholder"
            }
          >
            {selected ? selected.label : placeholder}
          </span>
          <ChevronDown size={16} />
        </button>
        {showClear && (
          <button
            type="button"
            className="behaviour-select-clear"
            aria-label="Clear selection"
            onClick={(event) => {
              event.stopPropagation();
              choose("");
            }}
          >
            <X size={14} />
          </button>
        )}
      </div>
      {open &&
        rect &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            ref={menuRef}
            className="behaviour-select-menu"
            style={panelStyle}
            role="listbox"
            id={listId}
            aria-label={ariaLabel}
          >
            <label className="behaviour-select-search">
              <Search size={15} />
              <input
                autoFocus
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder={searchPlaceholder}
                aria-label={searchPlaceholder}
              />
            </label>
            <div className="behaviour-select-options">
              {loading ? (
                <p className="behaviour-select-empty">Loading…</p>
              ) : filtered.length === 0 ? (
                <p className="behaviour-select-empty">No matches</p>
              ) : (
                filtered.map((option) => {
                  const active = option.value === value;
                  return (
                    <button
                      key={option.value}
                      type="button"
                      role="option"
                      aria-selected={active}
                      className={`behaviour-select-option ${active ? "active" : ""}`}
                      onClick={() => choose(option.value)}
                    >
                      <span className="behaviour-select-option-copy">
                        <strong>{option.label}</strong>
                        {option.hint ? <small>{option.hint}</small> : null}
                      </span>
                      {active ? <Check size={15} /> : null}
                    </button>
                  );
                })
              )}
            </div>
          </div>,
          document.body,
        )}
    </>
  );
}
