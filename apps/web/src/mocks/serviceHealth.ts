// MOCK DATA: Secondary services not yet monitored by the backend API.
// Displayed with a "sample data" badge in ServiceHealthPanel so they are never
// mistaken for live telemetry. The primary target service comes from /api/overview.

export interface ServiceHealthRow {
  name: string;
  status: "healthy" | "degraded" | "critical" | "unreachable";
  latencySeries: Array<{ t: number; v: number }>;
  isMock: boolean;
}

export const MOCK_SECONDARY_SERVICES: ServiceHealthRow[] = [
  {
    name: "payments-gateway",
    status: "healthy",
    latencySeries: [
      { t: 1, v: 32 },
      { t: 2, v: 35 },
      { t: 3, v: 31 },
      { t: 4, v: 34 },
      { t: 5, v: 30 },
      { t: 6, v: 33 },
    ],
    isMock: true,
  },
  {
    name: "postgres-primary",
    status: "healthy",
    latencySeries: [
      { t: 1, v: 8 },
      { t: 2, v: 9 },
      { t: 3, v: 11 },
      { t: 4, v: 8 },
      { t: 5, v: 9 },
      { t: 6, v: 7 },
    ],
    isMock: true,
  },
];
