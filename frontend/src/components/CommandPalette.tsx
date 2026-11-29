import { useEffect, useMemo, useRef, useState } from "react";
import { useLanguage } from "../i18n/LanguageContext";
import type { StateSnapshotResponse } from "../types/api";
import { normalizeSearch } from "../utils/format";

interface CommandItem {
  group: string;
  label: string;
  meta: string;
  run: () => Promise<void> | void;
}

interface CommandPaletteProps {
  open: boolean;
  onClose: () => void;
  data: StateSnapshotResponse | null;
  theme: "light" | "dark";
  onSelectLab: (labId: string) => void;
  onToggleTheme: () => void;
  onLogout: () => void;
}

export function CommandPalette({
  open,
  onClose,
  data,
  theme,
  onSelectLab,
  onToggleTheme,
  onLogout,
}: CommandPaletteProps) {
  const { t, toggleLang } = useLanguage();
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (open) {
      setQuery("");
      setActiveIndex(0);
      window.setTimeout(() => inputRef.current?.focus(), 0);
    }
  }, [open]);

  const commands = useMemo<CommandItem[]>(() => {
    const list: CommandItem[] = [];

    if (data && Array.isArray(data.labs)) {
      for (const lab of data.labs) {
        list.push({
          group: t("cmd.group.labs"),
          label: lab.name,
          meta: `${lab.lab_id} · ${
            lab.is_open_now ? t("common.open") : t("common.closed")
          }`,
          run: () => onSelectLab(lab.lab_id),
        });
      }
    }

    list.push(
      {
        group: t("cmd.group.system"),
        label:
          theme === "dark"
            ? t("topbar.switchToLight")
            : t("topbar.switchToDark"),
        meta: t("cmd.themeMeta"),
        run: onToggleTheme,
      },
      {
        group: t("cmd.group.system"),
        label: t("cmd.switchLang"),
        meta: t("cmd.langMeta"),
        run: toggleLang,
      },
      {
        group: t("cmd.group.system"),
        label: t("topbar.signOut"),
        meta: t("cmd.logoutMeta"),
        run: onLogout,
      }
    );

    return list;
  }, [
    data,
    theme,
    t,
    toggleLang,
    onSelectLab,
    onToggleTheme,
    onLogout,
  ]);

  const filtered = useMemo(() => {
    const q = normalizeSearch(query);
    if (!q) return commands;
    return commands.filter((item) =>
      normalizeSearch(`${item.group} ${item.label} ${item.meta}`).includes(q)
    );
  }, [commands, query]);

  useEffect(() => {
    if (activeIndex >= filtered.length) {
      setActiveIndex(Math.max(0, filtered.length - 1));
    }
  }, [filtered.length, activeIndex]);

  if (!open) return null;

  const execute = async (idx: number) => {
    const item = filtered[idx];
    if (!item) return;
    onClose();
    await item.run();
  };

  let lastGroup = "";

  return (
    <div
      id="cmd-palette"
      className="cmd-overlay"
      role="dialog"
      aria-modal="true"
      aria-label={t("cmd.aria")}
    >
      <div className="cmd-backdrop" onClick={onClose} />
      <div className="cmd-modal">
        <div className="cmd-search-bar">
          <svg
            width="16"
            height="16"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <circle cx="11" cy="11" r="8" />
            <line x1="21" y1="21" x2="16.65" y2="16.65" />
          </svg>
          <input
            ref={inputRef}
            type="text"
            id="cmd-input"
            className="cmd-input"
            placeholder={t("cmd.placeholder")}
            autoComplete="off"
            spellCheck={false}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setActiveIndex(0);
            }}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                if (filtered.length) {
                  setActiveIndex((prev) => (prev + 1) % filtered.length);
                }
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                if (filtered.length) {
                  setActiveIndex(
                    (prev) => (prev - 1 + filtered.length) % filtered.length
                  );
                }
              } else if (e.key === "Enter") {
                e.preventDefault();
                void execute(activeIndex);
              } else if (e.key === "Escape") {
                e.preventDefault();
                onClose();
              }
            }}
          />
          <kbd className="kbd-hint">ESC</kbd>
        </div>
        <div
          className="cmd-results"
          id="cmd-results"
          role="listbox"
          aria-label={t("cmd.resultsAria")}
        >
          {filtered.length === 0 ? (
            <div className="cmd-empty">{t("cmd.empty")}</div>
          ) : (
            filtered.map((item, idx) => {
              const showGroup = item.group !== lastGroup;
              lastGroup = item.group;
              const isActive = idx === activeIndex;
              return (
                <div key={`${item.group}-${item.label}`}>
                  {showGroup && (
                    <div className="cmd-group-label">{item.group}</div>
                  )}
                  <button
                    type="button"
                    className={`cmd-item ${isActive ? "is-active" : ""}`}
                    role="option"
                    aria-selected={isActive}
                    onClick={() => void execute(idx)}
                  >
                    <span>{item.label}</span>
                    <span className="cmd-item-meta mono">{item.meta}</span>
                  </button>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
