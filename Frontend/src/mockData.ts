import type {
  ActionHistoryItem,
  ApprovalItem,
  Briefing,
  Contact,
  DashboardSummary,
  RunDetail,
  RunSummary,
  WatchlistCompany,
} from "../api/client";

export const mockWatchlist: WatchlistCompany[] = [
  { id: "cmp-1", ticker: "AAPL", cik: "0000320193", name: "Apple Inc.", addedAt: "2026-08-21T12:00:00Z" },
  { id: "cmp-2", ticker: "MSFT", cik: "0000789019", name: "Microsoft Corporation", addedAt: "2026-08-20T09:12:00Z" },
  { id: "cmp-3", ticker: "NVDA", cik: "0001045810", name: "NVIDIA Corporation", addedAt: "2026-08-19T15:30:00Z" },
];

export const mockRuns: RunSummary[] = [
  {
    id: "run-sample-001",
    name: "Sample briefing · AAPL, MSFT, NVDA",
    status: "needs_approval",
    startedAt: "2026-08-24T21:05:00Z",
    completedAt: "2026-08-24T21:18:00Z",
    companies: ["AAPL", "MSFT", "NVDA"],
    filings: 4,
    federalRegisterItems: 2,
    conflicts: 1,
    sample: true,
  },
];

export const mockDashboard: DashboardSummary = {
  watchlistCount: mockWatchlist.length,
  activeRuns: 0,
  pendingApprovals: 1,
  verifiedClaims: 3,
  sourcesProcessed: 6,
  lastRunId: "run-sample-001",
  lastRunStatus: "needs_approval",
  recentRuns: mockRuns,
};

export const mockRunDetail: RunDetail = {
  ...mockRuns[0],
  timeline: [
    { id: "s1", label: "Plan scope", lane: "orchestration", status: "complete", detail: "Chose the companies, filing types, and regulatory topics.", startedAt: "21:05:00", completedAt: "21:05:14" },
    { id: "s2", label: "Collect sources", lane: "collection", status: "complete", detail: "Gathered SEC filings, reported numbers, and Federal Register notices.", startedAt: "21:05:14", completedAt: "21:06:02" },
    { id: "s3", label: "Compare filing language", lane: "analyst", status: "complete", detail: "Compared disclosure language against the prior period.", startedAt: "21:06:02", completedAt: "21:08:41" },
    { id: "s4", label: "Check reported numbers", lane: "analyst", status: "complete", detail: "Reconciled numeric claims against tagged financial facts.", startedAt: "21:06:02", completedAt: "21:09:11" },
    { id: "s5", label: "Assess regulatory exposure", lane: "analyst", status: "complete", detail: "Mapped agency rule changes to company exposure.", startedAt: "21:06:02", completedAt: "21:09:38" },
    { id: "s6", label: "Verify evidence", lane: "control", status: "complete", detail: "Cross-checked citations, numbers, and source support.", startedAt: "21:09:38", completedAt: "21:11:12" },
    { id: "s7", label: "Draft briefing", lane: "control", status: "complete", detail: "Assembled a concise briefing from verified findings.", startedAt: "21:11:12", completedAt: "21:12:44" },
    { id: "s8", label: "Challenge findings", lane: "control", status: "complete", detail: "Looked for unsupported claims and overstatements.", startedAt: "21:12:44", completedAt: "21:14:07" },
    { id: "s9", label: "Safety check", lane: "control", status: "complete", detail: "Confirmed approved recipients and review requirements.", startedAt: "21:14:07", completedAt: "21:15:24" },
    { id: "s10", label: "Prepare for review", lane: "control", status: "complete", detail: "Prepared the exact message for human review.", startedAt: "21:15:24", completedAt: "21:18:00" },
  ],
};

export const mockBriefing: Briefing = {
  runId: "run-sample-001",
  title: "Sample briefing · AAPL, MSFT, NVDA",
  generatedAt: "2026-08-24T21:17:00Z",
  executiveSummary:
    "Redline detected material Item 1A language changes at Apple, one verified numeric fact for Microsoft revenue, and one conflicting figure at NVIDIA that requires reviewer attention before the briefing is distributed.",
  claims: [
    {
      id: "clm-1",
      company: "AAPL",
      severity: "high",
      text: "Apple expanded supply-chain risk language tied to export controls and manufacturing concentration.",
      badges: [{ state: "source_supported", count: 2 }],
      citations: [
        {
          id: "cit-1",
          label: "10-K Item 1A",
          source: "EDGAR filing 0000320193-25-000001",
          type: "edgar_html",
          section: "Item 1A",
          span: "export controls",
          excerpt: "Our supply chain may be adversely affected by export controls.",
        },
      ],
    },
    {
      id: "clm-2",
      company: "MSFT",
      severity: "medium",
      text: "Microsoft reported revenue that matches the tagged financial fact for FY2025.",
      badges: [{ state: "xbrl_verified", count: 1 }],
      citations: [
        {
          id: "cit-2",
          label: "Revenue fact",
          source: "Company facts data",
          type: "section_fallback",
          section: "Financial statements",
          excerpt: "Revenue fact matched the tagged value within tolerance.",
        },
      ],
    },
    {
      id: "clm-3",
      company: "NVDA",
      severity: "high",
      text: "A narrative headcount figure at NVIDIA could not be reconciled to the tagged number and remains conflicting.",
      badges: [{ state: "conflicting", count: 1 }],
      citations: [
        {
          id: "cit-3",
          label: "MD&A narrative",
          source: "EDGAR filing",
          type: "edgar_html",
          section: "Item 7",
          excerpt: "Narrative headcount did not match the tagged employee count.",
        },
      ],
    },
  ],
};

export const mockApprovals: ApprovalItem[] = [
  {
    id: "apr-sample-001",
    runId: "run-sample-001",
    title: "Send briefing to Alex Morgan",
    risk: "medium",
    createdAt: "2026-08-24T21:18:00Z",
    actionType: "email",
    to: ["alex.morgan@example.com"],
    subject: "Redline briefing · AAPL, MSFT, NVDA",
    body:
      "Team,\n\nRedline prepared an evidence-backed briefing covering Apple, Microsoft, and NVIDIA. The report highlights one material Item 1A language change at Apple, a verified revenue figure at Microsoft, and one unresolved conflict at NVIDIA that we recommend confirming with the primary source before distributing externally.\n\nOpen the report inside Redline to review the evidence citations.",
    reason: "Recommended after verification found one conflict requiring reviewer attention.",
    runName: "Sample briefing · AAPL, MSFT, NVDA",
    runCompanies: ["AAPL", "MSFT", "NVDA"],
    runConflicts: 1,
    renderedActionBytes:
      "To: alex.morgan@example.com\nSubject: Redline briefing · AAPL, MSFT, NVDA\n\nTeam,\n\nRedline prepared an evidence-backed briefing covering Apple, Microsoft, and NVIDIA.",
  },
];

export const mockActions: ActionHistoryItem[] = [
  {
    id: "act-1",
    action: "email",
    actionType: "email",
    status: "sent",
    actor: "Maya Rivera",
    timestamp: "2026-08-23T18:04:00Z",
    bytesHash: "",
    runId: "run-sample-000",
    runName: "Weekly filings review",
    companies: ["AAPL"],
    subject: "Redline briefing · AAPL",
    recipient: "alex.morgan@example.com",
    outcome: "Delivered",
    delivered: true,
  },
  {
    id: "act-2",
    action: "email",
    actionType: "email",
    status: "rejected",
    actor: "Sam Chen",
    timestamp: "2026-08-23T12:11:00Z",
    bytesHash: "",
    runId: "run-sample-002",
    runName: "Regulatory monitor · TSLA",
    companies: ["TSLA"],
    subject: "Redline briefing · TSLA",
    recipient: "jordan.lee@example.com",
    outcome: "Rejected by reviewer",
    reason: "Wait for corrected numbers before distributing.",
    delivered: false,
  },
  {
    id: "act-3",
    action: "email",
    actionType: "email",
    status: "approved",
    actor: "Alex Patel",
    timestamp: "2026-08-22T22:36:00Z",
    bytesHash: "",
    runId: "run-sample-003",
    runName: "Quarterly overview",
    companies: ["MSFT", "NVDA"],
    subject: "Redline briefing · MSFT, NVDA",
    recipient: "alex.morgan@example.com",
    outcome: "Approved; delivery not confirmed",
    delivered: false,
  },
];

export const mockContacts: Contact[] = [
  { id: "con-1", name: "Alex Morgan", email: "alex.morgan@example.com", organization: "Investor Relations", allowlisted: true },
  { id: "con-2", name: "Jordan Lee", email: "jordan.lee@example.com", organization: "Compliance", allowlisted: true },
];
