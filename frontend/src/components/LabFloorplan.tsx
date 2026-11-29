import type { ReactNode } from "react";
import type { MachineDTO } from "../types/api";
import { useLanguage } from "../i18n/LanguageContext";

export type MonitorEdge = "left" | "right" | "top" | "bottom";

interface LabFloorplanProps {
  labId: string;
  machines: MachineDTO[];
  renderTile: (machine: MachineDTO, monitor: MonitorEdge) => ReactNode;
  stageId?: string;
  emptyMessage?: string;
}

const BENCH_COLUMNS_LEFT = ["A", "B", "C", "D"];
const BENCH_COLUMNS_RIGHT = ["E", "F", "G", "H"];

export function LabFloorplan({
  labId,
  machines,
  renderTile,
  stageId = "floorplan-stage",
  emptyMessage,
}: LabFloorplanProps) {
  const { t } = useLanguage();

  if (!machines.length) {
    return (
      <div className="ops-empty">
        <p>{emptyMessage ?? t("student.noMachines")}</p>
      </div>
    );
  }

  if (labId === "LAB-C2") {
    // B3 - Lab Azul (20 equipos):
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
      >
        <div className="azul-room-grid">
          <div className="azul-entry-door" aria-label={t("student.entryGate")}>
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
              <span>{t("student.entryGate")}</span>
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

          <section className="azul-wall-col" aria-label={t("student.leftWall")}>
            <div className="azul-wall-bench">
              <div className="azul-wall-stack">
                {leftWall.map((m) => renderTile(m, "left"))}
              </div>
            </div>
            <span className="azul-wall-label-v" aria-hidden="true">
              {t("student.leftWall")}
            </span>
          </section>

          <div className="azul-center-col">
            <section
              className="azul-top-wall-section"
              aria-label={t("student.topWall")}
            >
              <div className="azul-top-bench">
                <div className="table-3-row">
                  {topWall.map((m) => renderTile(m, "top"))}
                </div>
              </div>
              <div className="azul-top-label" aria-hidden="true">
                <span className="hairline-rule" />
                <span>{t("student.topWall")}</span>
                <span className="hairline-rule" />
              </div>
            </section>
            <div
              className="azul-walkway-zone"
              aria-label={t("student.mainWalkway")}
            >
              <span>{t("student.mainWalkway")}</span>
            </div>
          </div>

          <div className="azul-tables-col">
            <section
              className="double-table-h"
              aria-label={t("student.tableLabel", { n: 1 })}
            >
              <div className="table-3-row">
                {table1Top.map((m) => renderTile(m, "bottom"))}
              </div>
              <div className="table-spine-h" aria-hidden="true">
                <span className="spine-pin" />
                <span className="hairline-label">
                  {t("student.tableLabel", { n: 1 })}
                </span>
                <span className="spine-pin" />
              </div>
              <div className="table-3-row">
                {table1Bottom.map((m) => renderTile(m, "top"))}
              </div>
            </section>

            <section
              className="double-table-h"
              aria-label={t("student.tableLabel", { n: 2 })}
            >
              <div className="table-3-row">
                {table2Top.map((m) => renderTile(m, "bottom"))}
              </div>
              <div className="table-spine-h" aria-hidden="true">
                <span className="spine-pin" />
                <span className="hairline-label">
                  {t("student.tableLabel", { n: 2 })}
                </span>
                <span className="spine-pin" />
              </div>
              <div className="table-3-row">
                {table2Bottom.map((m) => renderTile(m, "top"))}
              </div>
            </section>
          </div>
        </div>
      </div>
    );
  }

  if (labId === "LAB-C1" || labId === "LAB-SJ1") {
    // B3 - Lab Rojo (24 equipos, 4 mesas) & Campus San Carlos (18 equipos, 3 mesas)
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
      >
        <div className="rojo-room-shell">
          <div className="rojo-entry-door" aria-label={t("student.entryGate")}>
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
              <span>{t("student.entryGate")}</span>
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
              <section
                key={tbl.num}
                className="double-table-v"
                aria-label={t("student.tableLabel", { n: tbl.num })}
              >
                <div className="table-3-col">
                  {tbl.left.map((m) => renderTile(m, "right"))}
                </div>
                <div className="table-hairline-v" aria-hidden="true">
                  <span className="hairline-rule-v" />
                  <span className="hairline-label-v">
                    {t("student.tableLabel", { n: tbl.num })}
                  </span>
                  <span className="hairline-rule-v" />
                </div>
                <div className="table-3-col">
                  {tbl.right.map((m) => renderTile(m, "left"))}
                </div>
              </section>
            ))}
          </div>
        </div>
      </div>
    );
  }

  if (labId === "LAB-SJ2") {
    // B3 - Tierra Media (32 equipos): Single-sided classroom facing right whiteboard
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
      >
        <div className="tm-room-shell">
          <div className="tm-entry-door" aria-label={t("student.entryGate")}>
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
              <span>{t("student.entryGate")}</span>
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
                  <section
                    key={tbl.num}
                    className="single-table-v"
                    aria-label={t("student.tableLabel", { n: tbl.num })}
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
                        {t("student.tableLabel", { n: tbl.num })}
                      </span>
                      <span className="hairline-rule-v" />
                    </div>
                  </section>
                ))}
              </div>

              <div className="tm-bottom-row">
                {[
                  { num: 4, items: b1 },
                  { num: 5, items: b2 },
                  { num: 6, items: b3 },
                ].map((tbl) => (
                  <section
                    key={tbl.num}
                    className="single-table-v"
                    aria-label={t("student.tableLabel", { n: tbl.num })}
                  >
                    <div className="table-3-col">
                      {tbl.items.map((m) => renderTile(m, "right"))}
                    </div>
                    <div className="table-hairline-v" aria-hidden="true">
                      <span className="hairline-rule-v" />
                      <span className="hairline-label-v">
                        {t("student.tableLabel", { n: tbl.num })}
                      </span>
                      <span className="hairline-rule-v" />
                    </div>
                  </section>
                ))}
              </div>
            </div>

            <div className="tm-whiteboard" aria-hidden="true">
              <span>{t("student.whiteboard")}</span>
            </div>
          </div>
        </div>
      </div>
    );
  }

  // Fallback generic grid
  const totalRows = Math.max(1, Math.ceil(machines.length / 8));
  return (
    <div className="floorplan-stage floorplan-b3" id={stageId}>
      <div className="floorplan-front-bar">
        <span>{t("student.entranceBar")}</span>
      </div>
      <div className="bench-area">
        <div className="bench-col-headers" aria-hidden="true">
          <span className="row-num-spacer" />
          <div className="bench-cluster-labels">
            {BENCH_COLUMNS_LEFT.map((col) => (
              <span key={col}>{col}</span>
            ))}
          </div>
          <div className="bench-aisle-label">{t("student.aisle")}</div>
          <div className="bench-cluster-labels">
            {BENCH_COLUMNS_RIGHT.map((col) => (
              <span key={col}>{col}</span>
            ))}
          </div>
          <span className="row-num-spacer" />
        </div>
        <div className="bench-grid">
          {Array.from({ length: totalRows }).map((_, r) => {
            const rowNum = r + 1;
            const rowSlice = machines.slice(r * 8, r * 8 + 8);
            const rightHasMachines = rowSlice.slice(4, 8).some(Boolean);
            return (
              <div key={rowNum} className="bench-row" role="group">
                <span className="row-num" aria-hidden="true">
                  {rowNum}
                </span>
                <div className="bench-cluster">
                  {rowSlice.slice(0, 4).map((m) => renderTile(m, "top"))}
                </div>
                <div className="bench-aisle" aria-hidden="true" />
                {rightHasMachines && (
                  <div className="bench-cluster">
                    {rowSlice.slice(4, 8).map((m) => renderTile(m, "top"))}
                  </div>
                )}
                <span className="row-num" aria-hidden="true">
                  {rowNum}
                </span>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
