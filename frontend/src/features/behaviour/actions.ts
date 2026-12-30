import { api } from "../../api";
import type {
  AssignmentsResponse,
  BehaviourMeta,
  CardPreview,
  GroupPlayersResponse,
  GroupsResponse,
  IncidentsResponse,
  IssueCardResponse,
  PlayersOverviewResponse,
  PlayerTimelineResponse,
  RestorationsResponse,
  StatsResponse,
} from "./types";

type QueryValue = string | number | boolean | null | undefined;

function query(params?: Record<string, QueryValue>): string {
  if (!params) return "";
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

export interface CardPayload {
  groupId: number;
  playerId: number;
  level: number;
  description: string;
}

export interface IssueCardPayload extends CardPayload {
  previewToken: string;
  idempotencyKey: string;
}

export function getMeta() {
  return api<BehaviourMeta>("/behaviour/meta/");
}

export function groupsOverview() {
  return api<GroupsResponse>("/behaviour/groups/");
}

export function playersOverview(params?: {
  q?: string;
  status?: string;
  restriction?: string;
  level?: number;
}) {
  return api<PlayersOverviewResponse>(`/behaviour/players/${query(params)}`);
}

export function groupPlayers(
  groupId: number,
  params?: {
    q?: string;
    status?: string;
    restriction?: string;
    level?: number;
  },
) {
  return api<GroupPlayersResponse>(
    `/behaviour/groups/${groupId}/players/${query(params)}`,
  );
}

export function playerTimeline(
  playerId: number,
  params?: { page?: number; pageSize?: number },
) {
  return api<PlayerTimelineResponse>(`/behaviour/players/${playerId}/timeline/${query(params)}`);
}

export function cardPreview(body: CardPayload) {
  return api<CardPreview>("/behaviour/cards/preview/", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function issueCard(body: IssueCardPayload) {
  return api<IssueCardResponse>(
    "/behaviour/cards/",
    { method: "POST", body: JSON.stringify(body) },
    false,
    body.idempotencyKey,
  );
}

export function revokeCard(incidentId: number, reason: string) {
  return api<{ ok: boolean; incident: import("./types").Incident }>(
    `/behaviour/incidents/${incidentId}/revoke/`,
    { method: "POST", body: JSON.stringify({ reason }) },
  );
}

export function unlockRestriction(restrictionId: number, reason: string) {
  return api<{ ok: boolean; restrictionId: number }>(
    `/behaviour/restrictions/${restrictionId}/unlock/`,
    { method: "POST", body: JSON.stringify({ reason }) },
  );
}

export function restorations(params?: {
  status?: string;
  groupId?: number;
}) {
  return api<RestorationsResponse>(`/behaviour/restorations/${query(params)}`);
}

export function completeRestoration(restorationId: number, notes: string) {
  return api<{ ok: boolean }>(`/behaviour/restorations/${restorationId}/complete/`, {
    method: "POST",
    body: JSON.stringify({ notes }),
  });
}

export function reopenRestoration(restorationId: number, reason = "") {
  return api<{ ok: boolean }>(`/behaviour/restorations/${restorationId}/reopen/`, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
}

export function incidents(params?: {
  q?: string;
  groupId?: number;
  workerId?: number;
  cardType?: string;
  level?: number;
  dateFrom?: string;
  dateTo?: string;
  page?: number;
  pageSize?: number;
}) {
  return api<IncidentsResponse>(`/behaviour/incidents/${query(params)}`);
}

export function stats(params?: {
  groupId?: number;
  workerId?: number;
  cardType?: string;
  level?: number;
  dateFrom?: string;
  dateTo?: string;
}) {
  return api<StatsResponse>(`/behaviour/stats/${query(params)}`);
}

export function assignments() {
  return api<AssignmentsResponse>("/behaviour/assignments/");
}
