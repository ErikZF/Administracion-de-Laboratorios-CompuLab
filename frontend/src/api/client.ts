import type {
  AdvanceClockRequest,
  AdvanceClockResponse,
  ApiErrorResponse,
  AssignShiftRequest,
  AssignShiftResponse,
  CancelReservationResponse,
  CheckinReservationResponse,
  CompleteReservationResponse,
  CloseMonthRequest,
  CloseMonthResponse,
  LoginRequest,
  LoginResponse,
  MarkAttendanceRequest,
  MarkAttendanceResponse,
  ReleaseNoShowsResponse,
  ReservationIdRequest,
  ReserveMachineRequest,
  ReserveMachineResponse,
  ResetDemoResponse,
  StateSnapshotResponse,
  ToggleMachineStatusRequest,
  ToggleMachineStatusResponse,
} from "../types/api";

export class ApiError extends Error {
  readonly code: string;
  readonly status: number;

  constructor(message: string, code: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
  }
}

async function requestJson<T>(url: string, options: RequestInit = {}): Promise<T> {
  const { headers: customHeaders, ...restOptions } = options;
  let response: Response;
  try {
    response = await fetch(url, {
      headers: {
        "Content-Type": "application/json",
        ...(customHeaders || {}),
      },
      ...restOptions,
    });
  } catch {
    throw new ApiError("Network request failed.", "NETWORK_ERROR", 0);
  }

  const text = await response.text();
  let payload: unknown = {};
  try {
    payload = text ? JSON.parse(text) : {};
  } catch {
    const fallback: ApiErrorResponse = {
      error: text.slice(0, 200) || "Invalid server response.",
      code: "INVALID_RESPONSE",
    };
    payload = fallback;
  }

  if (!response.ok) {
    const errPayload = payload as Partial<ApiErrorResponse>;
    throw new ApiError(
      errPayload.error || `HTTP ${response.status}`,
      response.status >= 500 ? "SERVER_ERROR" : errPayload.code || `HTTP_${response.status}`,
      response.status
    );
  }

  return payload as T;
}

export const apiClient = {
  /** 4.1 GET /api/state */
  getState(): Promise<StateSnapshotResponse> {
    return requestJson<StateSnapshotResponse>("/api/state", { method: "GET" });
  },

  /** 4.2 GET /api/payroll/export */
  getPayrollExportUrl(year: number, month: number): string {
    return `/api/payroll/export?year=${encodeURIComponent(year)}&month=${encodeURIComponent(month)}`;
  },

  /** 4.3 POST /api/shifts/assign */
  assignShift(body: AssignShiftRequest): Promise<AssignShiftResponse> {
    return requestJson<AssignShiftResponse>("/api/shifts/assign", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  /** 4.4 POST /api/reservations */
  reserveMachine(body: ReserveMachineRequest): Promise<ReserveMachineResponse> {
    return requestJson<ReserveMachineResponse>("/api/reservations", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  /** 4.5 POST /api/reservations/release-noshows */
  releaseNoShows(): Promise<ReleaseNoShowsResponse> {
    return requestJson<ReleaseNoShowsResponse>("/api/reservations/release-noshows", {
      method: "POST",
      body: "{}",
    });
  },

  /** 4.6 POST /api/reservations/checkin */
  checkinReservation(body: ReservationIdRequest): Promise<CheckinReservationResponse> {
    return requestJson<CheckinReservationResponse>("/api/reservations/checkin", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  /** 4.7 POST /api/reservations/cancel */
  cancelReservation(body: ReservationIdRequest): Promise<CancelReservationResponse> {
    return requestJson<CancelReservationResponse>("/api/reservations/cancel", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  /** POST /api/reservations/complete */
  completeReservation(
    body: ReservationIdRequest
  ): Promise<CompleteReservationResponse> {
    return requestJson<CompleteReservationResponse>("/api/reservations/complete", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  /** 4.8 POST /api/machines/toggle-status */
  toggleMachineStatus(
    body: ToggleMachineStatusRequest
  ): Promise<ToggleMachineStatusResponse> {
    return requestJson<ToggleMachineStatusResponse>("/api/machines/toggle-status", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  /** 4.9 POST /api/payroll/close */
  closeMonth(body: CloseMonthRequest): Promise<CloseMonthResponse> {
    return requestJson<CloseMonthResponse>("/api/payroll/close", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  /** 4.10 POST /api/attendance/mark */
  markAttendance(body: MarkAttendanceRequest): Promise<MarkAttendanceResponse> {
    return requestJson<MarkAttendanceResponse>("/api/attendance/mark", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  /** 4.11 POST /api/clock/advance */
  advanceClock(body: AdvanceClockRequest): Promise<AdvanceClockResponse> {
    return requestJson<AdvanceClockResponse>("/api/clock/advance", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  /** 4.12 POST /api/reset */
  resetDemo(): Promise<ResetDemoResponse> {
    return requestJson<ResetDemoResponse>("/api/reset", {
      method: "POST",
      body: "{}",
    });
  },

  /** 4.13 POST /api/auth/login */
  login(body: LoginRequest): Promise<LoginResponse> {
    return requestJson<LoginResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },
};
