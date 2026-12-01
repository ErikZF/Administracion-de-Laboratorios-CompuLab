/**
 * Authoritative CompuLab API & Domain TypeScript Contracts.
 * Must stay in sync with contracts/api-contract.md and contracts/types.ts.
 */

// ============================================================================
// Domain Enums & Primitives
// ============================================================================

export type RoleId = "student" | "assistant" | "coordinator" | "support";

export type AssistantCategory = "A" | "B";

export type AssistantStatus = "ACTIVE" | "RESIGNED" | "DISMISSED";

export type CoordinatorRole = "SUPPORT_COORDINATOR" | "LAB_COORDINATOR";

export type MachineStatus = "IN_SERVICE" | "OUT_OF_SERVICE";

export type ShiftStatus = "SCHEDULED" | "UNCOVERED" | "COMPLETED";

export type ReservationStatus =
  | "ACTIVE"
  | "CHECKED_IN"
  | "RELEASED_NO_SHOW"
  | "CANCELLED_BY_SYSTEM"
  | "CANCELLED_BY_STUDENT"
  | "COMPLETED";

export type AttendanceAction = "checkin" | "checkout";

/** ISO calendar date: "YYYY-MM-DD" */
export type IsoDateString = string;

/** 24-hour time: "HH:MM" */
export type TimeString = string;

/** ISO datetime: "YYYY-MM-DDTHH:MM" or "YYYY-MM-DDTHH:MM:SS" */
export type IsoDateTimeString = string;

/** [iso_year, iso_week] */
export type IsoWeekTuple = [number, number];

// ============================================================================
// Error Contract
// ============================================================================

export type ApiErrorCode =
  | "INVALID_REQUEST"
  | "INVARIANT_VIOLATION"
  | "UNAUTHORIZED"
  | "AUTHENTICATION_FAILED"
  | "AUTHORIZATION_ERROR"
  | "NOT_FOUND"
  | "OVERLAP_ERROR"
  | "WEEKLY_CAP_EXCEEDED"
  | "AVAILABILITY_REJECTED"
  | "INACTIVE_ASSISTANT"
  | "LAB_CLOSED"
  | "MACHINE_UNAVAILABLE"
  | "RESERVATION_LIMIT"
  | "MONTH_CLOSURE_ERROR"
  | "ATTENDANCE_ALREADY_OPEN"
  | "ATTENDANCE_TOO_SHORT"
  | "CLOCK_NOT_SIMULATED"
  | "DOMAIN_ERROR"
  | "INTERNAL_ERROR"
  | "INVALID_RESPONSE"
  // Client-side only codes (never sent by the backend):
  | "NETWORK_ERROR"
  | "SERVER_ERROR";

export interface ApiErrorResponse {
  error: string;
  code: ApiErrorCode | string;
}

// ============================================================================
// Domain DTOs (Serialized State Objects)
// ============================================================================

export interface AvailabilityBlockDTO {
  lab_id: string;
  weekday: number; // 0 (Mon) .. 6 (Sun)
  weekday_label: string;
  start_time: TimeString;
  end_time: TimeString;
}

export interface ShiftDTO {
  shift_id: string;
  lab_id: string;
  assistant_id: string;
  day_date: IsoDateString;
  weekday: number;
  weekday_label: string;
  start_time: TimeString;
  end_time: TimeString;
  duration_hours: number;
  status: ShiftStatus;
  qualifies_for_surcharge: boolean;
  accepted_outside_availability: boolean;
  iso_week: IsoWeekTuple;
}

export interface LabDTO {
  lab_id: string;
  name: string;
  campus: string;
  total_machines: number;
  in_service_count: number;
  out_of_service_count: number;
  is_open_now: boolean;
  active_shift: ShiftDTO | null;
  occupied_machines_now: number;
  weekly_shift_hours: number;
  weekly_reserved_hours: number;
  weekly_occupancy_percent: number;
}

export interface CoordinatorDTO {
  coordinator_id: string;
  full_name: string;
  email: string;
  role: CoordinatorRole;
  assigned_lab_id: string | null;
}

export interface AssistantDTO {
  assistant_id: string;
  student_id: string;
  full_name: string;
  email: string;
  category: AssistantCategory;
  weekly_hours_cap: number;
  assigned_hours_current_week: number;
  status: AssistantStatus;
  availability: AvailabilityBlockDTO[];
}

export interface StudentDTO {
  student_id: string;
  full_name: string;
  email: string;
  active: boolean;
  weekly_hours_used: number;
  weekly_hours_limit: number;
  has_occupying_reservation: boolean;
}

export interface MachineDTO {
  machine_id: string;
  lab_id: string;
  code: string;
  status: MachineStatus;
}

export interface ReservationDTO {
  reservation_id: string;
  lab_id: string;
  machine_id: string;
  student_id: string;
  day_date: IsoDateString;
  start_time: TimeString;
  end_time: TimeString;
  duration_hours: number;
  status: ReservationStatus;
  created_at: IsoDateTimeString;
  is_occupying: boolean;
  is_no_show_now: boolean;
}

export interface AttendanceRecordDTO {
  record_id: string;
  shift_id: string;
  assistant_id: string;
  lab_id: string;
  check_in: IsoDateTimeString;
  check_out: IsoDateTimeString | null;
  is_closed: boolean;
  worked_hours: number;
  qualifies_for_surcharge: boolean;
  iso_week: IsoWeekTuple;
}

export interface TariffPolicyDTO {
  policy_id: string;
  effective_from: IsoDateString;
  rate_cat_a: number;
  rate_cat_b: number;
  surcharge_percent: number;
  currency: string;
}

export interface PayrollLineDTO {
  assistant_id: string;
  assistant_name: string;
  category: AssistantCategory;
  regular_hours: number;
  surcharge_hours: number;
  unpaid_excess_hours: number;
  base_rate: number;
  surcharge_rate: number;
  total_pay: number;
  currency: string;
}

export interface ClosureDTO {
  year: number;
  month: number;
  period: string; // "YYYY-MM"
  closed_at: IsoDateTimeString;
  closed_by: string;
  tariff_policy_id: string;
  total_payout: number;
  currency: string;
  total_excess_hours: number;
  export_reference: string;
  filename: string;
  csv_content: string | null;
  lines: PayrollLineDTO[];
}

export interface NotificationSummaryDTO {
  recipient_id: string;
  subject: string;
  body: string;
}

export interface NotificationDTO extends NotificationSummaryDTO {
  index: number;
}

export interface ExportArtifactDTO {
  reference: string;
  filename: string;
  content_type: string;
  content: string;
}

export interface StateMetricsDTO {
  total_labs: number;
  open_labs_now: number;
  total_machines: number;
  in_service_machines: number;
  out_of_service_machines: number;
  active_reservations_now: number;
  eligible_no_shows_now: number;
  weekly_reservation_hours: number;
  weekly_shift_hours: number;
}

// ============================================================================
// Endpoint Request & Response Types
// ============================================================================

/** GET /api/state */
export interface StateSnapshotResponse {
  clock: IsoDateTimeString;
  clock_display: string;
  clock_date: IsoDateString;
  clock_time: TimeString;
  clock_weekday: number;
  clock_weekday_label: string;
  clock_iso_week: IsoWeekTuple;
  labs: LabDTO[];
  coordinators: CoordinatorDTO[];
  assistants: AssistantDTO[];
  students: StudentDTO[];
  shifts: ShiftDTO[];
  machines: MachineDTO[];
  reservations: ReservationDTO[];
  attendance_records: AttendanceRecordDTO[];
  tariff_policy: TariffPolicyDTO | null;
  closures: ClosureDTO[];
  notifications: NotificationDTO[];
  metrics: StateMetricsDTO;
}

/** POST /api/shifts/assign */
export interface AssignShiftRequest {
  coordinator_id: string;
  lab_id: string;
  assistant_id: string;
  day_date: IsoDateString;
  start_time: TimeString;
  end_time: TimeString;
  assistant_accepted_override?: boolean;
  shift_id?: string;
}

export interface AssignShiftResponse {
  shift: ShiftDTO;
}

/** POST /api/reservations */
export interface ReserveMachineRequest {
  student_id: string;
  lab_id: string;
  machine_id: string;
  day_date: IsoDateString;
  start_time: TimeString;
  end_time: TimeString;
  reservation_id?: string;
}

export interface ReserveMachineResponse {
  reservation: ReservationDTO;
}

/** POST /api/reservations/release-noshows */
export interface ReleaseNoShowsResponse {
  released_reservation_ids: string[];
  released_count: number;
}

/** POST /api/reservations/checkin | /cancel | /complete */
export interface ReservationIdRequest {
  reservation_id: string;
  actor_id: string;
}

export interface CheckinReservationResponse {
  reservation: ReservationDTO;
}

/** POST /api/reservations/cancel */
export interface CancelReservationResponse {
  reservation: ReservationDTO;
}

/** POST /api/reservations/complete */
export interface CompleteReservationResponse {
  reservation: ReservationDTO;
}

/** POST /api/machines/toggle-status */
export interface ToggleMachineStatusRequest {
  machine_id: string;
  /** Assistant on duty in the machine's lab, or (to mark it repaired) a coordinator of that lab. */
  actor_id: string;
}

export interface ToggleMachineStatusResponse {
  machine: MachineDTO;
  /** ACTIVE reservations cancelled by the system when the machine went out of service. */
  cancelled_reservation_ids: string[];
  notifications: NotificationSummaryDTO[];
}

/** POST /api/payroll/close */
export interface CloseMonthRequest {
  year: number;
  month: number;
  coordinator_id: string;
}

export interface CloseMonthResponse {
  closure: ClosureDTO;
  export_artifact: ExportArtifactDTO;
  notifications: NotificationSummaryDTO[];
}

/** POST /api/attendance/mark */
export interface MarkAttendanceRequest {
  assistant_id: string;
  shift_id?: string; // Required when action === "checkin"
  action: AttendanceAction;
}

export interface MarkAttendanceResponse {
  attendance: AttendanceRecordDTO;
}

/** POST /api/clock/advance */
export type AdvanceClockRequest =
  | {
      iso_datetime: IsoDateTimeString;
      minutes?: never;
      hours?: never;
      days?: never;
    }
  | {
      iso_datetime?: never;
      minutes?: number;
      hours?: number;
      days?: number;
    };

export interface AdvanceClockResponse {
  clock: IsoDateTimeString;
  clock_display: string;
}

/** POST /api/reset */
export interface ResetDemoResponse {
  status: "reset";
  clock: IsoDateTimeString;
}

/** POST /api/auth/login */
export interface LoginRequest {
  identifier: string;
  password: string;
}

export interface LoginResponse {
  role: RoleId;
  persona_id: string;
  full_name: string;
  token: string;
}
