// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
// Modified by TradingAgents Web contributors in 2026 to coordinate provider requests privately.

export {
  currentCoordinationContext,
  emptyCoordinationMetrics,
  type CoordinationContext,
  withCoordinationContext,
} from "./context.js";
export { ProviderRequestCoordinator, providerRequestCoordinator } from "./coordinator.js";
export {
  buildQuotaIdentity,
  coordinationRoot,
  resolveTauricQuotaIdentity,
  saveTauricQuotaMetadata,
  type QuotaIdentityInput,
} from "./identity.js";
export {
  classifyIdempotency,
  COORDINATION_MODES,
  defaultCoordinationPolicy,
  headerValue,
  parseCoordinationPolicy,
  rateLimitUntil,
  retryable,
  type CoordinationSettings,
  type ParsedCoordination,
} from "./policies.js";
export { CoordinationStateError, SharedCoordinationStore } from "./store.js";
export type {
  AttemptContext,
  AttemptResult,
  CoordinationClock,
  CoordinationEvent,
  CoordinationMetrics,
  CoordinationMode,
  CoordinationOutcome,
  CoordinationPolicy,
  CoordinationRuntime,
  CoordinationScope,
  HeaderSource,
  PhysicalRequest,
  QuotaIdentity,
  RequestIdempotency,
  RequestPhase,
  RequestPriority,
  SharedProcess,
  SharedQuotaState,
  SharedTicket,
  TerminalResult,
} from "./types.js";
