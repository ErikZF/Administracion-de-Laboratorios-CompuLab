import type { ReactNode } from "react";
import { Icon, type IconName } from "./Icon";
import { stationNumber } from "../utils/format";
import type { MachineDTO } from "../types/api";
import { useLanguage } from "../i18n/LanguageContext";

export type MonitorEdge = "left" | "right" | "top" | "bottom";

interface LabFloorplanProps {
  labId: string;
  /** Accessible name of the plan, e.g. "Plano de Laboratorio 1". */
  label?: string;
  machines: MachineDTO[];
  renderTile: (machine: MachineDTO, monitor: MonitorEdge) => ReactNode;
  stageId?: string;
  emptyMessage?: string;
}

/**
 * Surveyed layouts, keyed by lab id; if ids change, the machine count picks
 * the layout so the plan keeps working.
 */
function layoutFor(labId: string, count: number): "azul" | "tables" | "tm" | "generic" {
  if (labId === "LAB-C2") return "azul";
  if (labId === "LAB-C1" || labId === "LAB-SJ1") return "tables";
  if (labId === "LAB-SJ2") return "tm";
  if (count === 20) return "azul";
  if (count === 32) return "tm";
  if (count % 6 === 0) return "tables";
  return "generic";
}

export function LabFloorplan({
  labId,
  machines,
  renderTile,
  stageId = "floorplan-stage",
  emptyMessage,
  label,
}: LabFloorplanProps) {
  const { t } = useLanguage();

  if (!machines.length) {
    return (
      <p className="muted fp-empty">{emptyMessage ?? t("fp.noMachines")}</p>
    );
  }

  const layout = layoutFor(labId, machines.length);

  if (layout === "azul") {
    // LAB-C2 (20 stations): wall benches, two islands, entrance on the right wall.
    // Strict 3-column architectural layout + right-wall Entry doorway
    const leftWall = machines.slice(0, 5);
    const topWall = machines.slice(5, 8);
    const table1Top = machines.slice(8, 11);
    const table1Bottom = machines.slice(11, 14);
    const table2Top = machines.slice(14, 17);
    const table2Bottom = machines.slice(17, 20);

    return (
      <div
        className="floorplan-stage floorplan-b3 floorplan-azul-clean"
        id={stageId}
        role="group"
        aria-label={label}
      >
        <div className="azul-room-grid">
          <div className="azul-entry-door" aria-hidden="true">
            <span className="azul-entry-label">
              <svg
                width="13"
                height="13"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.2"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <line x1="19" y1="12" x2="5" y2="12" />
                <polyline points="12 19 5 12 12 5" />
              </svg>
              <span>{t("fp.entry")}</span>
            </span>
            <svg
              className="azul-door-swing"
              width="48"
              height="76"
              viewBox="0 0 48 76"
              fill="none"
              aria-hidden="true"
            >
              <rect className="door-wall-mask" x="44" y="10" width="6" height="56" />
              <rect className="door-jamb" x="43" y="7" width="5" height="4" />
              <rect className="door-jamb" x="43" y="65" width="5" height="4" />
              <path
                className="door-arc"
                d="M 46 14 A 48 48 0 0 0 -2 66"
                strokeWidth="1.25"
                strokeDasharray="3 3"
              />
              <line
                className="door-leaf"
                x1="46"
                y1="66"
                x2="-2"
                y2="66"
                strokeWidth="2.2"
                strokeLinecap="square"
              />
            </svg>
          </div>

          <div role="group" className="azul-wall-col" aria-label={t("fp.leftWall")}>
            <div className="azul-wall-bench">
              <div className="azul-wall-stack">
                {leftWall.map((m) => renderTile(m, "left"))}
              </div>
            </div>
            <span className="azul-wall-label-v" aria-hidden="true">
              {t("fp.leftWall")}
            </span>
          </div>

          <div className="azul-center-col">
            <div
                role="group"
              className="azul-top-wall-section"
              aria-label={t("fp.topWall")}
            >
              <div className="azul-top-bench">
                <div className="table-3-row">
                  {topWall.map((m) => renderTile(m, "top"))}
                </div>
              </div>
              <div className="azul-top-label" aria-hidden="true">
                <span className="hairline-rule" />
                <span>{t("fp.topWall")}</span>
                <span className="hairline-rule" />
              </div>
            </div>
            <div
              className="azul-walkway-zone"
              aria-hidden="true"
            >
              <span>{t("fp.walkway")}</span>
            </div>
          </div>

          <div className="azul-tables-col">
            <div
                role="group"
              className="double-table-h"
              aria-label={t("fp.table", { n: 1 })}
            >
              <div className="table-3-row">
                {table1Top.map((m) => renderTile(m, "bottom"))}
              </div>
              <div className="table-spine-h" aria-hidden="true">
                <span className="spine-pin" />
                <span className="hairline-label">
                  {t("fp.table", { n: 1 })}
                </span>
                <span className="spine-pin" />
              </div>
              <div className="table-3-row">
                {table1Bottom.map((m) => renderTile(m, "top"))}
              </div>
            </div>

            <div
                role="group"
              className="double-table-h"
              aria-label={t("fp.table", { n: 2 })}
            >
              <div className="table-3-row">
                {table2Top.map((m) => renderTile(m, "bottom"))}
              </div>
              <div className="table-spine-h" aria-hidden="true">
                <span className="spine-pin" />
                <span className="hairline-label">
                  {t("fp.table", { n: 2 })}
                </span>
                <span className="spine-pin" />
              </div>
              <div className="table-3-row">
                {table2Bottom.map((m) => renderTile(m, "top"))}
              </div>
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (layout === "tables") {
    // LAB-C1 (24 stations, 4 tables) and LAB-SJ1 (18 stations, 3 tables).
    const tableCount = Math.ceil(machines.length / 6);
    const tables = Array.from({ length: tableCount }, (_, idx) => {
      const base = idx * 6;
      return {
        num: idx + 1,
        left: machines.slice(base, base + 3),
        right: machines.slice(base + 3, base + 6),
      };
    });

    return (
      <div
        className="floorplan-stage floorplan-b3 floorplan-rojo-clean"
        id={stageId}
        role="group"
        aria-label={label}
      >
        <div className="rojo-room-shell">
          <div className="rojo-entry-door" aria-hidden="true">
            <svg
              className="rojo-door-swing"
              width="48"
              height="76"
              viewBox="0 0 48 76"
              fill="none"
              aria-hidden="true"
            >
              <rect className="door-wall-mask" x="-2" y="10" width="6" height="56" />
              <rect className="door-jamb" x="0" y="7" width="5" height="4" />
              <rect className="door-jamb" x="0" y="65" width="5" height="4" />
              <path
                className="door-arc"
                d="M 2 14 A 48 48 0 0 1 50 66"
                strokeWidth="1.25"
                strokeDasharray="3 3"
              />
              <line
                className="door-leaf"
                x1="2"
                y1="66"
                x2="50"
                y2="66"
                strokeWidth="2.2"
                strokeLinecap="square"
              />
            </svg>
            <span className="rojo-entry-label">
              <span>{t("fp.entry")}</span>
              <svg
                width="13"
                height="13"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.2"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <line x1="5" y1="12" x2="19" y2="12" />
                <polyline points="12 5 19 12 12 19" />
              </svg>
            </span>
          </div>

          <div className="rojo-room-grid">
            {tables.map((tbl) => (
              <div
                role="group"
                key={tbl.num}
                className="double-table-v"
                aria-label={t("fp.table", { n: tbl.num })}
              >
                <div className="table-3-col">
                  {tbl.left.map((m) => renderTile(m, "right"))}
                </div>
                <div className="table-hairline-v" aria-hidden="true">
                  <span className="hairline-rule-v" />
                  <span className="hairline-label-v">
                    {t("fp.table", { n: tbl.num })}
                  </span>
                  <span className="hairline-rule-v" />
                </div>
                <div className="table-3-col">
                  {tbl.right.map((m) => renderTile(m, "left"))}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    );
  }

  if (layout === "tm") {
    // LAB-SJ2 (32 stations): single-sided classroom facing the whiteboard.
    const t1 = machines.slice(0, 7);
    const t2 = machines.slice(7, 15);
    const t3 = machines.slice(15, 23);
    const b1 = machines.slice(23, 26);
    const b2 = machines.slice(26, 29);
    const b3 = machines.slice(29, 32);

    return (
      <div
        className="floorplan-stage floorplan-b3 floorplan-tm floorplan-tm-clean"
        id={stageId}
        role="group"
        aria-label={label}
      >
        <div className="tm-room-shell">
          <div className="tm-entry-door" aria-hidden="true">
            <span className="tm-entry-label">
              <svg
                width="13"
                height="13"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.2"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <line x1="12" y1="19" x2="12" y2="5" />
                <polyline points="5 12 12 5 19 12" />
              </svg>
              <span>{t("fp.entry")}</span>
            </span>
            <svg
              className="tm-door-swing"
              width="76"
              height="48"
              viewBox="0 0 76 48"
              fill="none"
              aria-hidden="true"
            >
              <rect className="door-wall-mask" x="10" y="44" width="56" height="6" />
              <rect className="door-jamb" x="7" y="43" width="4" height="5" />
              <rect className="door-jamb" x="65" y="43" width="4" height="5" />
              <path
                className="door-arc"
                d="M 66 46 A 48 48 0 0 0 14 -2"
                strokeWidth="1.25"
                strokeDasharray="3 3"
              />
              <line
                className="door-leaf"
                x1="14"
                y1="46"
                x2="14"
                y2="-2"
                strokeWidth="2.2"
                strokeLinecap="square"
              />
            </svg>
          </div>

          <div className="tm-room-grid">
            <div className="tm-tables-area">
              <div className="tm-top-row">
                {[
                  { num: 1, items: t1, hasEmptySlot: true },
                  { num: 2, items: t2, hasEmptySlot: false },
                  { num: 3, items: t3, hasEmptySlot: false },
                ].map((tbl) => (
                  <div
                role="group"
                    key={tbl.num}
                    className="single-table-v"
                    aria-label={t("fp.table", { n: tbl.num })}
                  >
                    <div className="table-8-col">
                      {tbl.items.map((m) => renderTile(m, "right"))}
                      {tbl.hasEmptySlot && (
                        <span className="tm-empty-slot" aria-hidden="true" />
                      )}
                    </div>
                    <div className="table-hairline-v" aria-hidden="true">
                      <span className="hairline-rule-v" />
                      <span className="hairline-label-v">
                        {t("fp.table", { n: tbl.num })}
                      </span>
                      <span className="hairline-rule-v" />
                    </div>
                  </div>
                ))}
              </div>

              <div className="tm-bottom-row">
                {[
                  { num: 4, items: b1 },
                  { num: 5, items: b2 },
                  { num: 6, items: b3 },
                ].map((tbl) => (
                  <div
                role="group"
                    key={tbl.num}
                    className="single-table-v"
                    aria-label={t("fp.table", { n: tbl.num })}
                  >
                    <div className="table-3-col">
                      {tbl.items.map((m) => renderTile(m, "right"))}
                    </div>
                    <div className="table-hairline-v" aria-hidden="true">
                      <span className="hairline-rule-v" />
                      <span className="hairline-label-v">
                        {t("fp.table", { n: tbl.num })}
                      </span>
                      <span className="hairline-rule-v" />
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="tm-whiteboard" aria-hidden="true">
              <span>{t("fp.whiteboard")}</span>
            </div>
          </div>
        </div>
      </div>
    );
  }

  // Generic layout for labs without a surveyed plan.
  return (
    <div className="floorplan-stage fp-generic" id={stageId} role="group" aria-label={label}>
      <div className="fp-generic-entry" aria-hidden="true">
        {t("fp.entry")}
      </div>
      <div className="fp-generic-grid">{machines.map((m) => renderTile(m, "top"))}</div>
    </div>
  );
}

/* ------------------------------------------------------------------------ */

export type StationState = "available" | "selected" | "busy" | "oos" | "mine" | "inuse";

const STATE_ICON: Partial<Record<StationState, IconName>> = {
  selected: "check",
  busy: "lock",
  oos: "wrench",
  mine: "user",
  inuse: "user",
};

/**
 * One workstation on the plan. State is conveyed by colour, an icon AND the
 * accessible name (WCAG 1.4.1). The monitor bar shows which way the seat faces.
 */
export function StationTile({
  machine,
  state,
  monitor,
  label,
  onClick,
  disabled,
  pressed,
}: {
  machine: MachineDTO;
  state: StationState;
  monitor: MonitorEdge;
  label: string;
  onClick?: () => void;
  disabled?: boolean;
  pressed?: boolean;
}) {
  const icon = STATE_ICON[state];
  return (
    <button
      key={machine.machine_id}
      type="button"
      className={`station station-${state} monitor-${monitor}`}
      onClick={onClick}
      disabled={disabled}
      aria-pressed={pressed}
      aria-label={label}
      title={label}
    >
      <span className="station-num">{stationNumber(machine.code)}</span>
      {icon && <Icon name={icon} size={12} strokeWidth={2.6} className="station-icon" />}
      <span className="station-monitor" aria-hidden="true" />
    </button>
  );
}

export function FloorplanLegend({ items, label }: { items: { state: StationState; text: string }[]; label: string }) {
  return (
    <ul className="fp-legend" aria-label={label}>
      {items.map((it) => (
        <li key={it.state}>
          <span className={`station station-${it.state} station-swatch`} aria-hidden="true">
            {STATE_ICON[it.state] && <Icon name={STATE_ICON[it.state]!} size={10} strokeWidth={2.8} className="station-icon" />}
          </span>
          {it.text}
        </li>
      ))}
    </ul>
  );
}
