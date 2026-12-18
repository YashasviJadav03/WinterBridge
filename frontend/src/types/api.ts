export type ItemType = 'BLANKET' | 'JACKET';
export type UserRole = 'coordinator' | 'volunteer' | 'viewer';
export type PlanStatus = 'READY' | 'UPDATING' | 'EMPTY';
export type DeliveryStatus = 'CLAIMED' | 'PICKED_UP' | 'DELIVERED' | 'CANCELLED';

export interface StockRecord {
  centerId: string;
  item: ItemType;
  received: number;
  available: number;
  reserved: number;
  inTransit: number;
  delivered: number;
}

export interface Center {
  id: string;
  name: string;
  lat: number;
  lon: number;
  active: boolean;
  createdAt: string;
  stock: StockRecord[];
}

export interface ShelterRequest {
  shelterId: string;
  item: ItemType;
  requested: number;
  committed: number;
  delivered: number;
  outstanding: number;
  priority: 1 | 2 | 3;
  createdAt: string;
  version: number;
}

export interface WeatherAdvisory {
  shelterId: string;
  lowC: number;
  forecastDate: string;
  fetchedAt: string;
  source: string;
  suggestedPriority: 1 | 2 | 3;
}

export interface Shelter {
  id: string;
  name: string;
  lat: number;
  lon: number;
  active: boolean;
  createdAt: string;
  requests: ShelterRequest[];
  weather?: WeatherAdvisory;
}

export interface PlanRow {
  rowId: string;
  centerId: string;
  shelterId: string;
  item: ItemType;
  qty: number;
  distanceKm: number;
  priority: 1 | 2 | 3;
  reason: string;
}

export interface UnmetNeed {
  shelterId: string;
  item: ItemType;
  qty: number;
  priority: 1 | 2 | 3;
}

export interface PlanData {
  planId: string | null;
  status: PlanStatus;
  basedOnEventCount: number;
  currentEventCount: number;
  generatedAt: string | null;
  algorithm: string;
  rows: PlanRow[];
  unmet: UnmetNeed[];
  metrics: {
    plannedUnits: number;
    unmetUnits: number;
    unitDistanceKm: number;
  };
}

export interface Delivery {
  id: string;
  centerId: string;
  shelterId: string;
  item: ItemType;
  qty: number;
  volunteerSub: string;
  status: DeliveryStatus;
  rowId: string;
  planId: string;
  version: number;
  cancelReason?: string;
  redirectedFrom?: string;
  createdAt: string;
  updatedAt: string;
}

export interface LedgerEntry extends StockRecord {
  centerName: string;
  invariantOk?: boolean;
}

export interface OverviewData {
  workspaceId: string;
  actor: { sub: string; role: UserRole };
  totals: {
    available: number;
    committed: number;
    delivered: number;
    unassignedNeed: number;
    requested?: number;
    fulfillmentPct?: number | null;
  };
  ledger: LedgerEntry[];
  planStatus: PlanStatus;
  urgentRequests: Array<
    Omit<ShelterRequest, 'createdAt' | 'version'> & { shelterName: string }
  >;
}

export interface AuditEvent {
  eventId: string;
  type: string;
  actor: string;
  entityId: string;
  data: Record<string, unknown>;
  createdAt: string;
}

export interface ApiErrorBody {
  code: string;
  message: string;
  requestId: string;
  details?: Record<string, unknown>;
}
