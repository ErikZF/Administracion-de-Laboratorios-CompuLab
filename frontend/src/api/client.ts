import type {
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

let authToken: string | null = null;
let unauthorizedHandler: (() => void) | null = null;

export function setAuthToken(token: string | null): void {
  authToken = token && token.trim().length > 0 ? token.trim() : null;
}

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

function buildAuthHeaders(extra?: HeadersInit): Record<string, string> {
  const headers: Record<string, string> = {};
  if (extra) {
    if (extra instanceof Headers) {
      extra.forEach((value, key) => {
        headers[key] = value;
      });
    } else if (Array.isArray(extra)) {
      for (const [key, value] of extra) {
        headers[key] = value;
      }
    } else {
      Object.assign(headers, extra);
    }
  }
  if (authToken && !headers.Authorization) {
    headers.Authorization = `Bearer ${authToken}`;
  }
  return headers;
}

async function requestJson<T>(url: string, options: RequestInit = {}): Promise<T> {
  const { headers: customHeaders, ...restOptions } = options;
  let response: Response;
  try {
    response = await fetch(url, {
      headers: buildAuthHeaders({
        "Content-Type": "application/json",
        ...(customHeaders instanceof Headers || Array.isArray(customHeaders)
          ? {}
          : (customHeaders as Record<string, string> | undefined)),
      }),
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
    const code =
      response.status >= 500
        ? "SERVER_ERROR"
        : errPayload.code || (response.status === 401 ? "UNAUTHORIZED" : `HTTP_${response.status}`);
    if (response.status === 401 && url !== "/api/auth/login") {
      unauthorizedHandler?.();
    }
    throw new ApiError(
      errPayload.error || `HTTP ${response.status}`,
      code,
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

  /** Authenticated CSV download for GET /api/payroll/export */
  async downloadPayrollExport(
    year: number,
    month: number,
    fallbackFilename?: string
  ): Promise<void> {
    const url = this.getPayrollExportUrl(year, month);
    let response: Response;
    try {
      response = await fetch(url, {
        method: "GET",
        headers: buildAuthHeaders(),
      });
    } catch {
      throw new ApiError("Network request failed.", "NETWORK_ERROR", 0);
    }

    if (!response.ok) {
      const text = await response.text();
      let errPayload: Partial<ApiErrorResponse> = {};
      try {
        errPayload = text ? (JSON.parse(text) as Partial<ApiErrorResponse>) : {};
      } catch {
        errPayload = { error: text.slice(0, 200) };
      }
      if (response.status === 401) {
        unauthorizedHandler?.();
      }
      throw new ApiError(
        errPayload.error || `HTTP ${response.status}`,
        errPayload.code || (response.status === 401 ? "UNAUTHORIZED" : `HTTP_${response.status}`),
        response.status
      );
    }

    const blob = await response.blob();
    const disposition = response.headers.get("Content-Disposition") || "";
    const match = /filename="?([^";]+)"?/i.exec(disposition);
    const filename =
      match?.[1] ||
      fallbackFilename ||
      `becas_payroll_${String(year).padStart(4, "0")}_${String(month).padStart(2, "0")}.csv`;

    const objectUrl = URL.createObjectURL(blob);
    try {
      const link = document.createElement("a");
      link.href = objectUrl;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
    } finally {
      URL.revokeObjectURL(objectUrl);
    }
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

  /** 4.11 POST /api/auth/login */
  login(body: LoginRequest): Promise<LoginResponse> {
    return requestJson<LoginResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },
};
