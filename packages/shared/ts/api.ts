import {
  EvidenceLabel,
  ProcessingStatus,
  RightsType,
  StepPatchAction,
  SupportedLanguage,
  UploadAssetType,
} from "./enums";
import type {
  Frame,
  Quantity,
  RecipeDocument,
  RecipeStep,
  SafeError,
} from "./models";

export interface CreateSessionRequest {
  languageCode: string;
  rightsType: RightsType;
  consentConfirmed: boolean;
  sourceUrl?: string | null;
  attributionText?: string | null;
  retentionDays?: number;
}

export interface CreateSessionResponse {
  sessionId: string;
  ownerToken: string;
  status: ProcessingStatus;
  languageCode: SupportedLanguage;
  retentionUntil: string;
  createdAt: string;
}

export interface UploadUrlRequest {
  assetType: UploadAssetType;
  fileName: string;
  contentType: "video/mp4" | "image/jpeg";
  contentLengthBytes: number;
  timestampMs?: number | null;
}

export interface UploadUrlResponse {
  objectKey: string;
  uploadUrl: string;
  method: "PUT";
  expiresAt: string;
  requiredHeaders: Record<string, string>;
}

export interface CompleteUploadRequest {
  sourceVideoKey: string;
  durationSec: number;
  hasAudio?: boolean;
  frames: Frame[];
}

export interface CompleteUploadResponse {
  sessionId: string;
  status: ProcessingStatus;
  jobId: string;
  acceptedFrameCount: number;
}

export interface SessionStatusResponse {
  sessionId: string;
  status: ProcessingStatus;
  stageProgressPct: number;
  languageCode: SupportedLanguage;
  rightsType: RightsType;
  attributionText?: string | null;
  consentConfirmed: boolean;
  durationSec?: number | null;
  frameCount: number;
  draftVersion: number;
  activeJobId?: string | null;
  error?: SafeError | null;
  createdAt: string;
  updatedAt: string;
  retentionUntil: string;
}

export type GetRecipeResponse = RecipeDocument;

export interface PatchStepRequest {
  action?: StepPatchAction;
  expectedVersion: number;
  instruction?: string | null;
  quantity?: Quantity | null;
  cue?: string | null;
  evidenceLabel?: EvidenceLabel | null;
  flagReason?: string | null;
  mergeTargetStepIds?: string[];
  splitInstructions?: string[];
}

export interface PatchStepResponse {
  sessionId: string;
  draftVersion: number;
  sessionStatus: ProcessingStatus;
  updatedSteps: RecipeStep[];
}

export interface DeleteSessionResponse {
  sessionId: string;
  status: ProcessingStatus;
  deletedObjectsCount: number;
  message: string;
}

export interface ApiErrorResponse {
  error: SafeError;
}
