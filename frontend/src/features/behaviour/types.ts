export type StaffRole = "worker" | "admin";
export type CardType = "yellow" | "red";

export interface IncidentCategory {
  id: number;
  level: number;
  label: string;
  levelLabel?: string;
}

export interface LevelMeta {
  level: number;
  label: string;
  description: string;
  shortLabel: string;
}

export interface BehaviourMeta {
  role: StaffRole;
  categories: IncidentCategory[];
  cardTypes: { value: CardType; label: string }[];
  levels: LevelMeta[];
}

export interface AccountStatus {
  code: string;
  label: string;
  restricted: boolean;
  activeCount: number;
}

export interface GroupOverviewItem {
  id: number;
  name: string;
  programmeId: number;
  programmeName: string;
  memberCount: number;
  overview: {
    yellowCards: number;
    redCards: number;
    sessionLocked: number;
    restorativeLocked: number;
    outstandingRestorations: number;
  };
}

export interface GroupsResponse {
  currentDate: string;
  role: StaffRole;
  groups: GroupOverviewItem[];
}

export interface PlayerRow {
  id: number;
  gamertag: string;
  username: string;
  yellowCount: number;
  streak: number;
  multiplier: number;
  status: AccountStatus;
  restrictionLabels: string[];
}

export interface GroupOption {
  id: number;
  name: string;
  programmeName?: string;
}

export interface PlayerOverviewItem extends PlayerRow {
  groups: { id: number; name: string; programmeName: string }[];
}

export interface PlayersOverviewResponse {
  currentDate: string;
  items: PlayerOverviewItem[];
  count: number;
}

export interface GroupPlayersResponse {
  group: {
    id: number;
    name: string;
    programmeId: number;
    programmeName: string;
  };
  sessionDate: string;
  items: PlayerRow[];
}

export interface CardPreviewRestriction {
  kind: string;
  label: string;
  requiredRestorative: boolean;
  expiresAt: string | null;
}

export interface CardPreview {
  player: { id: number; gamertag: string };
  group: { id: number; name: string; programmeId: number; programmeName: string };
  cardType: CardType;
  cardTypeLabel: string;
  level: number;
  levelLabel: string;
  levelDescription: string;
  autoEscalated: boolean;
  existingYellowCount: number;
  category: { id: number; label: string } | null;
  description: string;
  multiplierBefore: number;
  multiplierAfter: number;
  streakBefore: number;
  streakAfter: number;
  attendanceXpReversal: number;
  resetStreak: boolean;
  accountStatus: AccountStatus;
  accountStatusAfter: AccountStatus;
  restriction: CardPreviewRestriction | null;
  sessionDate: string;
  previewToken: string;
}

export interface RestrictionEvent {
  id: number;
  kind: string;
  label: string;
  actor: string | null;
  note: string;
  at: string;
}

export interface IncidentRestriction {
  id: number;
  kind: string;
  label: string;
  requiredRestorative: boolean;
  startsAt: string;
  expiresAt: string | null;
  endedAt: string | null;
  endedBy: string | null;
  endReason: string;
  unlockReason: string;
  eventHistory: RestrictionEvent[];
}

export interface IncidentRestoration {
  id: number;
  status: "outstanding" | "completed" | "cancelled";
  completedBy: string | null;
  completedAt: string | null;
  notes: string;
}

export interface Incident {
  id: number;
  player: { id: number; gamertag: string };
  group: { id: number; name: string };
  sessionDate: string;
  cardType: CardType;
  cardTypeLabel: string;
  level: number;
  levelLabel: string;
  autoEscalated: boolean;
  category: string;
  description: string;
  issuedBy: { id: number; username: string; name: string };
  issuedAt: string;
  multiplierBefore: number;
  multiplierAfter: number;
  streakBefore: number;
  streakAfter: number;
  attendanceXpReversed: number;
  revoked: boolean;
  revokedAt: string | null;
  revokedBy: string | null;
  restoration: IncidentRestoration | null;
  revokeReason: string;
  restriction: IncidentRestriction | null;
}

export interface PlayerTimelineResponse {
  player: { id: number; gamertag: string; username: string };
  accountStatus: AccountStatus;
  hiddenRestrictions: boolean;
  count: number;
  page: number;
  pageSize: number;
  incidents: Incident[];
}

export interface RestorationRow {
  id: number;
  incidentId: number;
  player: { id: number; gamertag: string };
  group: { id: number; name: string };
  level: number;
  levelLabel: string;
  status: "outstanding" | "completed";
  createdAt: string;
  completedBy: string | null;
  completedAt: string | null;
  notes: string;
  issuedAt: string;
}

export interface RestorationsResponse {
  count: number;
  items: RestorationRow[];
}

export interface IncidentsResponse {
  count: number;
  page: number;
  pageSize: number;
  items: Incident[];
}

export interface StatsResponse {
  totals: {
    cards: number;
    yellow: number;
    red: number;
    reversedXp: number;
    lockedPlayers: number;
    outstandingRestorations: number;
    completedRestorations: number;
  };
  byLevel: { level: number; label: string; count: number }[];
  byGroup: { groupId: number; groupName: string; cards: number; reversedXp: number }[];
  byWorker: { workerId: number; workerName: string; username: string; cards: number }[];
  restrictions: { kind: string; label: string; count: number }[];
  missingPointAudit: {
    incidentId: number;
    player: string;
    groupId: number;
    groupName: string;
    cardType: CardType;
    level: number;
    amount: number;
    issuedAt: string;
    issuedBy: string;
    sessionDate: string;
  }[];
}

export interface AssignmentsResponse {
  groups: {
    id: number;
    name: string;
    programmeId: number;
    programmeName: string;
    workerIds: number[];
  }[];
  workers: { id: number; username: string; name: string }[];
}

export interface IssueCardResponse {
  incident: Incident;
  created: boolean;
}
