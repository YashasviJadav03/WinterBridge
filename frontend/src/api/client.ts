import type {
  ApiErrorBody,
  AuditEvent,
  Center,
  Delivery,
  ItemType,
  OverviewData,
  PlanData,
  Shelter,
  ShelterRequest,
  StockRecord,
  WeatherAdvisory,
} from '../types/api';

const API_BASE = (import.meta.env.VITE_API_URL ?? '').replace(/\/+$/, '');

export class ApiClientError extends Error {
  status: number;
  code: string;
  requestId: string;
  details?: Record<string, unknown>;

  constructor(status: number, body: ApiErrorBody) {
    super(body.message || 'Request failed');
    this.status = status;
    this.code = body.code;
    this.requestId = body.requestId;
    this.details = body.details;
  }
}

export function mapUiErrorMessage(err: unknown): string {
  if (err instanceof ApiClientError) {
    switch (err.code) {
      case 'ALREADY_CLAIMED':
      case 'STALE_PLAN':
      case 'STOCK_CONFLICT':
      case 'DEMAND_CONFLICT':
        return 'Already claimed or changed. Refreshing available deliveries.';
      case 'RETRY_LATER':
        return 'Busy right now. Try again.';
      case 'NEEDS_REDIRECT':
        return 'Some goods are already on the way. Redirect them first.';
      case 'BELOW_DELIVERED':
        return 'Requested quantity cannot be below delivered units.';
      default:
        return err.message || 'Could not update. Try again.';
    }
  }
  return 'Could not update. Try again.';
}

type TokenGetter = () => Promise<string | null>;
let getTokenFn: TokenGetter = async () => null;

export function setTokenProvider(fn: TokenGetter): void {
  getTokenFn = fn;
}

async function request<T>(
  path: string,
  options: RequestInit & { timeoutMs?: number } = {},
): Promise<T> {
  const { timeoutMs = 15000, ...init } = options;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const token = await getTokenFn();
    const headers = new Headers(init.headers);
    if (token) headers.set('Authorization', `Bearer ${token}`);
    if (init.body && !headers.has('Content-Type')) {
      headers.set('Content-Type', 'application/json');
    }

    const res = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers,
      signal: controller.signal,
    });
    const json = (await res.json().catch(() => ({}))) as {
      data?: T;
      error?: ApiErrorBody;
    };
    if (!res.ok) {
      throw new ApiClientError(
        res.status,
        json.error ?? {
          code: 'HTTP_ERROR',
          message: 'Could not update. Try again.',
          requestId: 'client',
        },
      );
    }
    return json.data as T;
  } finally {
    clearTimeout(timer);
  }
}

export const api = {
  overview: () => request<OverviewData>('/overview'),
  centers: () => request<Center[]>('/centers'),
  createCenter: (body: { name: string; lat: number; lon: number }) =>
    request<Center>('/centers', { method: 'POST', body: JSON.stringify(body) }),
  addStock: (centerId: string, body: { item: ItemType; quantity: number }) =>
    request<StockRecord>(`/centers/${centerId}/stock`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  shelters: () => request<Shelter[]>('/shelters'),
  createShelter: (body: { name: string; lat: number; lon: number }) =>
    request<Shelter>('/shelters', { method: 'POST', body: JSON.stringify(body) }),
  upsertRequest: (
    shelterId: string,
    item: ItemType,
    body: { requested: number; priority: 1 | 2 | 3; expectedVersion: number },
  ) =>
    request<ShelterRequest>(`/shelters/${shelterId}/requests/${item}`, {
      method: 'PUT',
      body: JSON.stringify(body),
    }),
  plan: () => request<PlanData>('/plan'),
  refreshPlan: () => request<PlanData>('/plan/refresh', { method: 'POST' }),
  deliveries: () => request<Delivery[]>('/deliveries'),
  claimDelivery: (rowId: string, qty: number, idempotencyKey: string) =>
    request<Delivery>('/deliveries/claim', {
      method: 'POST',
      headers: { 'Idempotency-Key': idempotencyKey },
      body: JSON.stringify({ rowId, qty }),
    }),
  pickupDelivery: (id: string) =>
    request<Delivery>(`/deliveries/${id}/pickup`, { method: 'POST' }),
  completeDelivery: (id: string) =>
    request<Delivery>(`/deliveries/${id}/complete`, { method: 'POST' }),
  cancelDelivery: (id: string, reason?: string) =>
    request<Delivery>(`/deliveries/${id}/cancel`, {
      method: 'POST',
      body: JSON.stringify(reason ? { reason } : {}),
    }),
  redirectDelivery: (id: string, toShelterId: string) =>
    request<Delivery>(`/deliveries/${id}/redirect`, {
      method: 'POST',
      body: JSON.stringify({ toShelterId }),
    }),
  refreshWeather: () => request<WeatherAdvisory[]>('/weather/refresh', { method: 'POST' }),
  events: (limit = 30, cursor?: string, type?: string) => {
    const params = new URLSearchParams({ limit: String(limit) });
    if (cursor) params.set('cursor', cursor);
    if (type) params.set('type', type);
    return request<{ items: AuditEvent[]; nextCursor: string | null }>(
      `/events?${params.toString()}`,
    );
  },
};
