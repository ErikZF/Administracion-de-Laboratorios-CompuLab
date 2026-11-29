import {
  COORD_TAB_LABELS_BY_LANG,
  LAB_CAMPUS_LABELS_BY_LANG,
  LAB_ROOM_LABELS_BY_LANG,
  SHORT_WEEKDAYS_SUNDAY_FIRST,
  type Language,
  type TranslateFn,
  type TranslationKey,
} from "../i18n/translations";
import type { RoleId, StateSnapshotResponse } from "../types/api";

export function getLabDisplayName(
  labId: string,
  lang: Language,
  fallbackName?: string
): string {
  return COORD_TAB_LABELS_BY_LANG[lang]?.[labId] || fallbackName || labId;
}

export function getLabCampusLabel(
  labId: string,
  lang: Language,
  fallbackCampus?: string
): string {
  return LAB_CAMPUS_LABELS_BY_LANG[lang]?.[labId] || fallbackCampus || "";
}

export function getLabFullLabel(
  labId: string,
  lang: Language,
  fallbackName?: string,
  fallbackCampus?: string
): string {
  if (LAB_ROOM_LABELS_BY_LANG[lang]?.[labId]) {
    return LAB_ROOM_LABELS_BY_LANG[lang][labId];
  }
  const name = fallbackName || labId;
  return fallbackCampus ? `${fallbackCampus} • ${name}` : name;
}

export interface RoleOption {
  id: RoleId;
  labelKey: TranslationKey;
}

export const ROLES: RoleOption[] = [
  { id: "student", labelKey: "role.student" },
  { id: "assistant", labelKey: "role.assistant" },
  { id: "coordinator", labelKey: "role.coordinator" },
  { id: "support", labelKey: "role.support" },
];

export function getShortWeekdayFromIso(
  isoDateStr: string | null | undefined,
  lang: Language,
  fallback = ""
): string {
  if (typeof isoDateStr !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(isoDateStr)) {
    return fallback;
  }
  const [y, m, d] = isoDateStr.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  if (Number.isNaN(dt.getTime())) return fallback;
  return SHORT_WEEKDAYS_SUNDAY_FIRST[lang][dt.getUTCDay()] || fallback;
}

export function isWeekendIso(isoDateStr: string | null | undefined): boolean {
  if (typeof isoDateStr !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(isoDateStr)) {
    return false;
  }
  const [y, m, d] = isoDateStr.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  if (Number.isNaN(dt.getTime())) return false;
  const day = dt.getUTCDay();
  return day === 0 || day === 6;
}

export function nextWeekdayIso(isoDateStr: string): string {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(isoDateStr)) return isoDateStr;
  const [y, m, d] = isoDateStr.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  if (Number.isNaN(dt.getTime())) return isoDateStr;
  const day = dt.getUTCDay();
  if (day === 6) dt.setUTCDate(dt.getUTCDate() + 2);
  else if (day === 0) dt.setUTCDate(dt.getUTCDate() + 1);
  return dt.toISOString().slice(0, 10);
}

export const DEFAULT_PERSONA_BY_ROLE: Record<RoleId, string> = {
  student: "202401001",
  assistant: "A-01",
  coordinator: "C-C1",
  support: "C-SUP",
};

export interface PersonaOption {
  id: string;
  name: string;
  meta: string;
}

export function formatCRC(amount: number | string | null | undefined): string {
  const num = Number(amount || 0);
  return (
    "₡" +
    num.toLocaleString("es-CR", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    })
  );
}

export function getInitials(fullName: string | null | undefined): string {
  const cleaned = String(fullName || "")
    .replace(/\([^)]*\)/g, "")
    .trim();
  const parts = cleaned.split(/\s+/).filter(Boolean);
  if (!parts.length) return "--";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
}

export function normalizeSearch(value: string | null | undefined): string {
  return String(value ?? "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .trim();
}

export function getPersonasForRole(
  data: StateSnapshotResponse | null,
  role: RoleId,
  t?: TranslateFn,
  lang: Language = "es"
): PersonaOption[] {
  if (!data) return [];
  const inactiveText = t ? t("persona.inactive") : "Inactive";
  const coordText = t ? t("persona.coordination") : "Coordination";
  const supCoordText = t
    ? t("persona.supportCoordination")
    : "Support Coordination";

  if (role === "student") {
    return (data.students || []).map((s) => ({
      id: s.student_id,
      name: s.full_name,
      meta: s.active ? s.student_id : `${s.student_id} · ${inactiveText}`,
    }));
  }
  if (role === "assistant") {
    return (data.assistants || []).map((a) => ({
      id: a.assistant_id,
      name: a.full_name,
      meta: `${a.assistant_id} · Cat. ${a.category}${
        a.status !== "ACTIVE" ? ` · ${inactiveText}` : ""
      }`,
    }));
  }
  if (role === "coordinator") {
    const labCoords = (data.coordinators || []).filter(
      (c) => c.role === "LAB_COORDINATOR"
    );
    const list = labCoords.length ? labCoords : data.coordinators || [];
    return list.map((c) => {
      const lab = (data.labs || []).find((l) => l.lab_id === c.assigned_lab_id);
      return {
        id: c.coordinator_id,
        name: c.full_name,
        meta: lab
          ? getLabDisplayName(lab.lab_id, lang, lab.name)
          : c.assigned_lab_id || coordText,
      };
    });
  }
  if (role === "support") {
    const supCoords = (data.coordinators || []).filter(
      (c) => c.role === "SUPPORT_COORDINATOR"
    );
    const list = supCoords.length ? supCoords : data.coordinators || [];
    return list.map((c) => ({
      id: c.coordinator_id,
      name: c.full_name,
      meta: supCoordText,
    }));
  }
  return [];
}

export function resolveSelectedPersonaId(
  data: StateSnapshotResponse | null,
  role: RoleId,
  selectedByRole: Record<RoleId, string>
): string {
  const fallbackDefault = DEFAULT_PERSONA_BY_ROLE[role];
  if (!data) {
    return selectedByRole[role] || fallbackDefault;
  }
  const personas = getPersonasForRole(data, role);
  const current = selectedByRole[role];
  if (current && personas.some((p) => p.id === current)) {
    return current;
  }
  const def = personas.find((p) => p.id === fallbackDefault) || personas[0];
  return def ? def.id : fallbackDefault;
}

export function formatHours(val: number | string | null | undefined): string {
  const num = Number(val || 0);
  if (Number.isInteger(num)) return String(num);
  return num.toFixed(1).replace(/\.0$/, "");
}
