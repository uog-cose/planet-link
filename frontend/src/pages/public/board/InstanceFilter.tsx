import { useEffect, useMemo, useRef, useState } from "react";
import { Check, ChevronDown, Search } from "lucide-react";
import { api } from "../../../api";
import { t } from "../../../i18n";

export type Instance = { id: number | string; name: string; location?: string };

const MENU_LIMIT = 30;

/** The board's one control: choose which programme to show. */
export function InstanceFilter({
  items,
  total,
  value,
  onChange,
}: {
  items: Instance[];
  total: number;
  value: string;
  onChange: (id: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<Instance[]>(items);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [active, setActive] = useState(0);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const search = query.trim();

  useEffect(() => setFound(items), [items]);

  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => {
      if (root.current && !root.current.contains(e.target as Node))
        setOpen(false);
    };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);

  // Large programme lists are searched on the server, as before.
  useEffect(() => {
    if (!open || !search) return;
    const id = window.setTimeout(() => {
      setBusy(true);
      setFailed(false);
      api<{ items: Instance[] }>(
        `/public/instances/?q=${encodeURIComponent(search)}&_=${Date.now()}`,
        { cache: "no-store" },
      )
        .then((x) => setFound(Array.isArray(x.items) ? x.items : []))
        .catch(() => setFailed(true))
        .finally(() => setBusy(false));
    }, 220);
    return () => window.clearTimeout(id);
  }, [open, search]);

  const selected =
    found.find((x) => String(x.id) === value) ||
    items.find((x) => String(x.id) === value);

  const visible = useMemo(() => {
    const source = search ? found : items;
    const seen = new Set<string>();
    return (selected && !source.some((x) => String(x.id) === value)
      ? [selected, ...source]
      : source
    )
      .filter((x) => {
        const id = String(x.id);
        if (seen.has(id)) return false;
        seen.add(id);
        return true;
      })
      .slice(0, MENU_LIMIT);
  }, [items, found, search, selected, value]);

  useEffect(() => {
    if (!open) return;
    const at = visible.findIndex((x) => String(x.id) === value);
    setActive(at >= 0 ? at : 0);
  }, [open, visible, value]);

  if (total < 2) return null;

  const close = (refocus = true) => {
    setOpen(false);
    setQuery("");
    if (refocus) trigger.current?.focus();
  };
  const pick = (item?: Instance) => {
    if (!item) return;
    onChange(String(item.id));
    close();
  };
  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") {
      e.preventDefault();
      close();
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!open) return setOpen(true);
      const step = e.key === "ArrowDown" ? 1 : -1;
      setActive((i) => (i + step + visible.length) % Math.max(1, visible.length));
    } else if (e.key === "Enter" && open && e.target !== trigger.current) {
      e.preventDefault();
      pick(visible[active]);
    }
  };

  return (
    <div className="pb-filter" ref={root} onKeyDown={onKeyDown}>
      <button
        ref={trigger}
        type="button"
        className="pb-filter-btn"
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        <span>
          <small>{t("selectInstance")}</small>
          <b>{selected?.name || t("selectInstance")}</b>
        </span>
        <ChevronDown aria-hidden="true" />
      </button>
      {open && (
        <div className="pb-filter-menu">
          <label className="pb-filter-search">
            <Search aria-hidden="true" />
            <input
              autoFocus
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t("searchInstances")}
              aria-label={t("searchInstances")}
            />
          </label>
          <ul role="listbox" aria-label={t("selectInstance")}>
            {visible.map((item, i) => {
              const isSelected = String(item.id) === value;
              return (
                <li
                  key={item.id}
                  role="option"
                  aria-selected={isSelected}
                  data-active={i === active}
                  onMouseEnter={() => setActive(i)}
                  onClick={() => pick(item)}
                >
                  <span>
                    <b>{item.name}</b>
                    {item.location && <small>{item.location}</small>}
                  </span>
                  {isSelected && <Check aria-hidden="true" />}
                </li>
              );
            })}
          </ul>
          {!visible.length && (
            <p className="pb-filter-note">
              {busy ? t("searching") : failed ? t("errorBody") : t("noMatches")}
            </p>
          )}
          {!search && total > MENU_LIMIT && (
            <p className="pb-filter-note">{t("searchProgramsToNarrow")}</p>
          )}
        </div>
      )}
    </div>
  );
}
