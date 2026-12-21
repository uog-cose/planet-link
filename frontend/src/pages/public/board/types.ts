export type PublicGroup = {
  id?: number;
  name: string;
  xp: number;
  averageXpPerMember?: number;
  eligibleMembers?: number;
  ranked?: boolean;
  rank?: number | null;
};

export type PublicEvent = {
  id?: number;
  title?: string;
  locationName?: string;
  startAt?: string | null;
  endAt?: string | null;
  status?: string;
  lat?: number;
  lng?: number;
  pinEnabled?: boolean;
  directionsUrl?: string;
};

export type PeriodKey = "weekly" | "monthly" | "overall";

export type PublicData = {
  programme?: string;
  location?: string;
  targetXp?: number;
  collectiveXp?: number;
  groups?: PublicGroup[];
  groupMetrics?: PublicGroup[];
  groupLeaderboards?: Partial<Record<PeriodKey, PublicGroup[]>>;
  groupScoring?: { method?: string; minimumGroupSize?: number };
  highRisers?: Array<{ name: string; xp: number; skills?: number }>;
  stats?: {
    participants?: number;
    skillsCompleted?: number;
    challengesCompleted?: number;
    attendanceToday?: number;
    attendanceRegistered?: number;
    attendanceRate?: number;
  };
  challengeProgress?: { total?: number; active?: number; completed?: number };
  currentEvent?: PublicEvent | null;
  nextEvent?: PublicEvent | null;
  lastEvent?: PublicEvent | null;
  events?: PublicEvent[];
  theme?: string;
  themeConfig?: Record<string, string>;
  visibility?: Record<string, boolean>;
  mapAccessGranted?: boolean;
  instances?: Array<{ id: number; name: string; location?: string }>;
  instanceCount?: number;
  instanceId?: number | null;
};

export type SceneKey = "risers" | "challenges" | "checkin" | "event";
