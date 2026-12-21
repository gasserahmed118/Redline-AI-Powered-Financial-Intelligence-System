export type RunStatus = "queued" | "running" | "needs_approval" | "complete" | "failed";
export type VerificationState =
  | "xbrl_verified"
  | "inline_xbrl_verified"
  | "source_supported"
  | "unverified"
  | "conflicting";
export type EvidenceType = "pdf" | "edgar_html" | "section_fallback";
export type TimelineStepStatus = "pending" | "running" | "complete" | "failed";

export interface WatchlistCompany {
  id: string;
  ticker: string;
  cik: string;
  name: string;
  addedAt: string;
  securityType?: string;
}

export interface CompanySearchResult {
  ticker: string;
  cik: string;
  name: string;
  exchange?: string;
  securityType?: string;
}

export interface CatalogPage {
  items: CompanySearchResult[];
  page: number;
  pageSize: number;
  total: number;
  totalPages: number;
  exchanges?: string[];
}

export interface RunSummary {
  id: string;
  name: string;
  status: RunStatus;
  startedAt: string;
  completedAt?: string;
  companies: string[];
  ciks?: string[];
  filings: number;
  federalRegisterItems: number;
  conflicts: number;
  sample?: boolean;
  dataSource?: "live" | "sample";
  analysisType?: string;
  analysisTitle?: string;
  comparisonPeriod?: string;
  sourcesRetrievedAt?: string;
  failedStage?: string | null;
  error?: string | null;
  insufficientEvidence?: boolean;
}

export interface TimelineStep {
  id: string;
  label: string;
  lane: "orchestration" | "collection" | "analyst" | "control";
  status: TimelineStepStatus;
  startedAt?: string;
  completedAt?: string;
  detail: string;
}

export interface RunDetail extends RunSummary {
  timeline: TimelineStep[];
  liveFilings?: Array<{
    form?: string;
    filingDate?: string;
    accession?: string;
    url?: string;
  }>;
}

export interface Citation {
  id: string;
  label: string;
  source: string;
  type: EvidenceType;
  page?: number;
  bbox?: string;
  section?: string;
  span?: string;
  url?: string;
  excerpt: string;
  form?: string;
  filingDate?: string;
  accession?: string;
  cik?: string;
  reportPeriod?: string;
  contentHash?: string;
}

export interface VerificationBadge {
  state: VerificationState;
  count: number;
}

export interface Claim {
  id: string;
  text: string;
  company: string;
  severity: "low" | "medium" | "high";
  priorityRationale?: string;
  whyItMatters?: string;
  whyItMattersKind?: string;
  followUps?: string[];
  badges: VerificationBadge[];
  citations: Citation[];
  cik?: string;
}

export interface Briefing {
  runId: string;
  title: string;
  generatedAt: string;
  executiveSummary: string;
  claims: Claim[];
  analysisKind?: "live" | "sample";
  sourcesRetrievedAt?: string;
  analysisType?: string;
  analysisTitle?: string;
  comparisonPeriod?: string;
  kpiRows?: Array<Record<string, unknown>>;
  riskDeltas?: Array<Record<string, unknown>>;
  materialEvents?: Array<Record<string, unknown>>;
  coverage?: Record<string, unknown>;
  analystActions?: string[];
  recommendedAudienceRoles?: string[];
  coverageNotes?: string[];
}

export interface RecipientMatch {
  contactId: string;
  name: string;
  email: string;
  organization?: string;
  roles: string[];
  suggestedBecause: string;
  selected?: boolean;
}

export interface RecipientRecommendations {
  recommendedRoles: string[];
  matches: RecipientMatch[];
  autoSelected: boolean;
  instruction: string;
}

export interface ApprovalItem {
  id: string;
  runId: string;
  title: string;
  renderedActionBytes: string;
  createdAt: string;
  risk: "low" | "medium" | "high";
  actionType?: string;
  to?: string[];
  subject?: string;
  body?: string;
  reason?: string;
  runName?: string;
  runCompanies?: string[];
  runConflicts?: number;
  sample?: boolean;
  dataSource?: "live" | "sample";
  analysisType?: string;
  analysisTitle?: string;
  status?: string;
  conflictsResolved?: boolean;
  recipientRecommendations?: RecipientRecommendations;
  emailDelivery?: "connected" | "not_connected";
  emailDeliveryMessage?: string | null;
}

export interface ActionHistoryItem {
  id: string;
  action: string;
  actionType?: string;
  status: "approved" | "rejected" | "sent" | "edited" | "prepared";
  actor: string;
  timestamp: string;
  bytesHash: string;
  runId?: string | null;
  runName?: string | null;
  companies?: string[];
  subject?: string | null;
  recipient?: string | null;
  recipients?: string[];
  outcome?: string | null;
  delivered?: boolean;
  reason?: string | null;
}

export interface Contact {
  id: string;
  name: string;
  email: string;
  organization: string;
  allowlisted: boolean;
}

export interface DashboardSummary {
  watchlistCount: number;
  activeRuns: number;
  pendingApprovals: number;
  verifiedClaims: number;
  verifiedClaimsLive?: number;
  verifiedClaimsSample?: number;
  sourcesProcessed?: number;
  sourcesProcessedLive?: number;
  sourcesProcessedSample?: number;
  liveRuns?: number;
  sampleRuns?: number;
  lastRunId?: string | null;
  lastRunStatus?: RunStatus | null;
  recentRuns: RunSummary[];
}

export interface AnalysisTask {
  id: string;
  title: string;
  summary: string;
  forms: string[];
  unsupported_security_types?: string[];
}

export interface SystemStatus {
  ok: boolean;
  service: string;
  runs: number;
  lastRunId?: string | null;
  lastRunStatus?: string | null;
  sourcesProcessed: number;
  verifiedClaims: number;
  pendingApprovals: number;
  liveAnalysisAvailable?: boolean;
  liveAnalysisMessage?: string | null;
}

export interface StartRunOptions {
  name?: string;
  live?: boolean;
  sample?: boolean;
  ticker?: string;
  analysis_type?: string;
  comparison_period?: string;
}

const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...options?.headers,
    },
    ...options,
  });

  if (!response.ok) {
    let message = "That request could not be completed. Please try again.";
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string" && body.detail.trim()) {
        message = body.detail;
      }
    } catch {
      /* keep friendly fallback */
    }
    throw new Error(message);
  }

  return response.json() as Promise<T>;
}

export const api = {
  status: () => request<SystemStatus>("/status"),
  dashboard: () => request<DashboardSummary>("/dashboard"),
  watchlist: () => request<WatchlistCompany[]>("/watchlist"),
  addCompany: (company: { ticker: string; cik?: string; name?: string }) =>
    request<WatchlistCompany>("/watchlist", {
      method: "POST",
      body: JSON.stringify(company),
    }),
  removeCompany: (id: string) => request<void>(`/watchlist/${id}`, { method: "DELETE" }),
  companiesSearch: (q: string, limit = 8) =>
    request<CompanySearchResult[]>(
      `/companies/search?q=${encodeURIComponent(q)}&limit=${limit}`,
    ),
  companiesCatalog: (opts?: {
    page?: number;
    pageSize?: number;
    q?: string;
    exchange?: string;
    analyzable?: boolean;
  }) => {
    const page = opts?.page ?? 1;
    const pageSize = opts?.pageSize ?? 25;
    const q = opts?.q ?? "";
    const exchange = opts?.exchange ?? "";
    const params = new URLSearchParams({
      page: String(page),
      page_size: String(pageSize),
    });
    if (q) params.set("q", q);
    if (exchange) params.set("exchange", exchange);
    if (opts?.analyzable) params.set("analyzable", "true");
    return request<CatalogPage>(`/companies/catalog?${params.toString()}`);
  },
  runs: () => request<RunSummary[]>("/runs"),
  run: (id: string) => request<RunDetail>(`/runs/${id}`),
  briefing: (id: string) => request<Briefing>(`/runs/${id}/briefing`),
  approvals: (source: "live" | "sample" | "all" = "live") =>
    request<ApprovalItem[]>(`/approvals?source=${source}`),
  approve: (id: string) => request<ActionHistoryItem>(`/approvals/${id}/approve`, { method: "POST" }),
  reject: (id: string, reason: string) =>
    request<ActionHistoryItem>(`/approvals/${id}/reject`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  resolveConflicts: (id: string, note: string) =>
    request<ApprovalItem>(`/approvals/${id}/resolve-conflicts`, {
      method: "POST",
      body: JSON.stringify({ note }),
    }),
  requestChanges: (id: string, reason: string) =>
    request<ActionHistoryItem>(`/approvals/${id}/request-changes`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  shareApproval: (id: string, contactIds: string[]) =>
    request<ActionHistoryItem>(`/approvals/${id}/share`, {
      method: "POST",
      body: JSON.stringify({ contact_ids: contactIds }),
    }),
  editApproval: (id: string, patch: { body?: string; renderedActionBytes?: string }) =>
    request<ApprovalItem>(`/approvals/${id}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  actions: () => request<ActionHistoryItem[]>("/actions"),
  contacts: () => request<Contact[]>("/contacts"),
  addContact: (contact: Pick<Contact, "name" | "email" | "organization">) =>
    request<Contact>("/contacts", {
      method: "POST",
      body: JSON.stringify(contact),
    }),
  removeContact: (id: string) => request<void>(`/contacts/${id}`, { method: "DELETE" }),
  startRun: (opts?: StartRunOptions | string) => {
    const body =
      typeof opts === "string"
        ? { name: opts || "Watchlist briefing", sample: true, live: false }
        : {
            name: opts?.name || "Watchlist briefing",
            live: Boolean(opts?.live),
            sample: opts?.sample ?? !opts?.live,
            ticker: opts?.ticker,
            analysis_type: opts?.analysis_type,
            comparison_period: opts?.comparison_period,
          };
    return request<RunSummary>("/runs", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },
  analysisTasks: () => request<{ items: AnalysisTask[] }>("/analysis-tasks"),
  cancelRun: (runId: string) =>
    request<{ cancelled: boolean }>(`/runs/${runId}/cancel`, { method: "POST" }),
  downloadPdfUrl: (runId: string) => `${API_URL}/reports/${runId}/pdf`,
  downloadPdf: async (runId: string, filename?: string) => {
    const response = await fetch(`${API_URL}/reports/${runId}/pdf`);
    if (!response.ok) throw new Error(`PDF download failed (${response.status})`);
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename || `redline-report-${runId}.pdf`;
    a.click();
    URL.revokeObjectURL(url);
  },
};
