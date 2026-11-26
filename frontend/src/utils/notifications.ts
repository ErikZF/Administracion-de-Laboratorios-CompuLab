import type { Language, TranslateFn } from "../i18n/translations";
import type { NotificationDTO, RoleId, StateSnapshotResponse } from "../types/api";
import { formatDateShort, formatHours, stationNumber } from "./format";
import { labName } from "./rules";

export type NotificationTone = "success" | "warning" | "info";

export interface LocalizedNotification {
  id: number;
  tone: NotificationTone;
  title: string;
  body: string;
}

/** Notifications addressed to the signed-in person only (privacy). */
export function notificationsFor(data: StateSnapshotResponse, role: RoleId, personaId: string): NotificationDTO[] {
  const ids = new Set([personaId]);
  if (role === "assistant") {
    const a = data.assistants.find((x) => x.assistant_id === personaId);
    if (a) ids.add(a.assistant_id);
  }
  return data.notifications.filter((n) => ids.has(n.recipient_id)).reverse();
}

// The backend writes every notification in Spanish (subject + body). Known
// messages are recognised by their Spanish subject and rebuilt from translation
// keys, so the Spanish and the English UI both show a short, consistent text;
// anything unknown is shown as sent.
const DATE_RE = /(\d{4}-\d{2}-\d{2})/;
const TIMES_RE = /(\d{2}:\d{2})(?::\d{2})?\D+(\d{2}:\d{2})/;
const PERIOD_RE = /\((\d{4}-\d{2})\)/;

/** Lab mentioned in a notification body: by name (longest first), else by ID. */
function labIn(body: string, data: StateSnapshotResponse): string {
  const byName = [...data.labs].sort((a, b) => b.name.length - a.name.length).find((l) => body.includes(l.name));
  if (byName) return byName.name;
  const labId = body.match(/\b(LAB-[A-Z0-9-]+)\b/)?.[1];
  return labId ? labName(data, labId) : "";
}

export function localizeNotification(
  n: NotificationDTO,
  data: StateSnapshotResponse,
  lang: Language,
  t: TranslateFn
): LocalizedNotification {
  const subject = n.subject;
  const body = n.body;
  const date = body.match(DATE_RE)?.[1];
  const times = body.slice(date ? body.indexOf(date) + 10 : 0).match(TIMES_RE);
  const when = date ? `${formatDateShort(date, lang)}${times ? `, ${times[1]}–${times[2]}` : ""}` : "";
  const lab = labIn(body, data);
  const reservationId = body.match(/reserva\s+(\S+)/i)?.[1] ?? "";
  const station = stationNumber(body.match(/equipo\s+(\S+)/i)?.[1] ?? "");

  if (/^reserva confirmada/i.test(subject)) {
    return {
      id: n.index,
      tone: "success",
      title: t("notif.reservationConfirmed"),
      body: t("notif.reservationConfirmedBody", { station, lab, when }),
    };
  }
  if (/^reserva liberada/i.test(subject)) {
    return { id: n.index, tone: "warning", title: t("notif.released"), body: t("notif.releasedBody", { id: reservationId }) };
  }
  if (/^reserva cancelada/i.test(subject) && /fuera de servicio/i.test(subject)) {
    return {
      id: n.index,
      tone: "warning",
      title: t("notif.cancelled"),
      body: t("notif.cancelledMachineBody", { id: reservationId, station, when }),
    };
  }
  if (/^reserva cancelada/i.test(subject) && /sin asistente/i.test(subject)) {
    return {
      id: n.index,
      tone: "warning",
      title: t("notif.cancelled"),
      body: t("notif.cancelledUncoveredBody", { id: reservationId, lab, when }),
    };
  }
  if (/^reserva cancelada/i.test(subject)) {
    return { id: n.index, tone: "warning", title: t("notif.cancelled"), body };
  }
  if (/^turno no cubierto/i.test(subject)) {
    const who = data.assistants.find((a) => body.includes(`(${a.assistant_id})`))?.full_name ?? "";
    return {
      id: n.index,
      tone: "warning",
      title: t("notif.uncovered"),
      body: who ? t("notif.uncoveredBody", { who, lab, when }) : `${lab} · ${when}`,
    };
  }
  if (/^nuevo turno asignado/i.test(subject)) {
    return { id: n.index, tone: "info", title: t("notif.shiftAssigned"), body: `${lab} · ${when}` };
  }
  if (/tope sin pagar/i.test(subject)) {
    const hrs = Number(body.match(/([\d.]+)\s*h\b/i)?.[1] ?? 0);
    const period = subject.match(PERIOD_RE)?.[1] ?? "";
    return {
      id: n.index,
      tone: "warning",
      title: t("notif.excess", { period }),
      body: t("notif.excessBody", { hours: formatHours(hrs, lang) }),
    };
  }
  if (/^mes cerrado/i.test(subject)) {
    const period = subject.match(PERIOD_RE)?.[1] ?? "";
    const count = body.match(/con\s+(\d+)/i)?.[1] ?? "";
    return {
      id: n.index,
      tone: "success",
      title: t("notif.closed", { period }),
      body: t("notif.closedBody", { count }),
    };
  }
  return { id: n.index, tone: "info", title: subject, body };
}
