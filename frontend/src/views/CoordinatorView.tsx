import { SchedulePlanner } from "../components/SchedulePlanner";
import type { ShowToast } from "../components/ToastRegion";
import { Badge, EmptyState, PageHeader } from "../components/ui";
import { useLanguage } from "../i18n/LanguageContext";
import type { StateSnapshotResponse } from "../types/api";
import { cleanName, formatDateShort } from "../utils/format";
import { getNow, nextOpening } from "../utils/rules";

interface ViewProps {
  data: StateSnapshotResponse;
  personaId: string;
  onRefresh: () => Promise<void>;
  onToast: ShowToast;
}

export function CoordinatorView({ data, personaId, onRefresh, onToast }: ViewProps) {
  const { t, lang } = useLanguage();
  const me = data.coordinators.find((c) => c.coordinator_id === personaId);
  const lab = data.labs.find((l) => l.lab_id === me?.assigned_lab_id);
  if (!me || !lab) {
    return <EmptyState icon="lock" title={t("coord.noLab")} />;
  }
  const now = getNow(data);
  const responsible = lab.active_shift
    ? data.assistants.find((a) => a.assistant_id === lab.active_shift?.assistant_id)
    : undefined;
  const opening = nextOpening(data, lab.lab_id);
  return (
    <>
      <PageHeader
        title={t("coord.title", { lab: lab.name })}
        subtitle={t("coord.subtitle", { campus: lab.campus })}
        aside={
          <div className="lab-now">
            {lab.is_open_now ? (
              <Badge tone="success" icon="check">
                {t("lab.openNow")}
              </Badge>
            ) : (
              <Badge tone="neutral" icon="lock">
                {t("lab.closedNow")}
              </Badge>
            )}
            <span className="small muted">
              {lab.is_open_now && lab.active_shift
                ? t("lab.attendedBy", { name: cleanName(responsible?.full_name), until: lab.active_shift.end_time })
                : opening
                  ? t("lab.opensAt", {
                      when: opening.day_date === now.date ? opening.start_time : `${formatDateShort(opening.day_date, lang)} ${opening.start_time}`,
                    })
                  : t("lab.noUpcoming")}
            </span>
          </div>
        }
      />
      <SchedulePlanner data={data} coordinatorId={me.coordinator_id} labIds={[lab.lab_id]} onRefresh={onRefresh} onToast={onToast} />
    </>
  );
}
