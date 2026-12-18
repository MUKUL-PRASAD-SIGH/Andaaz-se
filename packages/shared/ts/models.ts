import {
  ErrorCode,
  EvidenceLabel,
  FrameOrientation,
  FrameQualityLabel,
  FrameSeekStatus,
  GestureClass,
  ProcessingStatus,
  QuantityExactness,
  ReviewStatus,
  RightsType,
  StepOrigin,
  SupportedLanguage,
} from "./enums";

export const MAX_CLIP_DURATION_SEC = 120;
export const MIN_CLIP_DURATION_SEC = 1;
export const MAX_FRAMES_PER_SESSION = 50;
export const LOW_CONFIDENCE_THRESHOLD = 0.7;

export interface SafeError {
  code: ErrorCode;
  message: string;
  retryable: boolean;
  stage?: ProcessingStatus | null;
  occurredAt: string;
}

export interface Session {
  sessionId: string;
  ownerId: string;
  status: ProcessingStatus;
  languageCode: SupportedLanguage;
  sourceVideoKey?: string | null;
  durationSec?: number | null;
  rightsType: RightsType;
  sourceUrl?: string | null;
  attributionText?: string | null;
  consentConfirmed: boolean;
  createdAt: string;
  updatedAt: string;
  retentionUntil: string;
  activeJobId?: string | null;
  draftVersion: number;
  frameCount: number;
  hasAudio?: boolean | null;
  error?: SafeError | null;
  deletedAt?: string | null;
}

export interface Frame {
  timestampMs: number;
  frameKey: string;
  width: number;
  height: number;
  qualityLabel: FrameQualityLabel;
  checksum: string;
  orientation?: FrameOrientation | null;
  seekStatus?: FrameSeekStatus;
}

export interface TranscriptWord {
  word: string;
  startMs: number;
  endMs: number;
  confidence: number;
  isLowConfidence: boolean;
  rawItemRef: string;
}

export interface TranscriptSpan {
  spanId: string;
  text: string;
  startMs: number;
  endMs: number;
  wordConfidence: number;
  languageCode: SupportedLanguage;
  rawItemRef: string;
  words: TranscriptWord[];
  hasLowConfidenceWords: boolean;
}

export interface Observation {
  observationId: string;
  frameRefs: string[];
  visibleIngredients: string[];
  visibleAction?: string | null;
  textureCue?: string | null;
  gestureClass: GestureClass;
  limitations: string[];
  timestampWindowStartMs: number;
  timestampWindowEndMs: number;
  rawModelOutputRef?: string | null;
}

export interface Quantity {
  spokenText?: string | null;
  normalizedValue?: number | null;
  unit?: string | null;
  exactness: QuantityExactness;
}

export interface RecipeStep {
  stepId: string;
  order: number;
  instruction: string;
  sourceLanguageQuote?: string | null;
  transcriptRefs: string[];
  frameRefs: string[];
  observationRefs: string[];
  evidenceLabel: EvidenceLabel;
  evidenceReason: string;
  quantity: Quantity;
  cue?: string | null;
  gestureClass?: GestureClass | null;
  startMs?: number | null;
  endMs?: number | null;
  reviewStatus: ReviewStatus;
  origin: StepOrigin;
  version: number;
  isFlagged: boolean;
  flagReason?: string | null;
  mergedFromStepIds: string[];
  splitFromStepId?: string | null;
  lastEditedBy: string;
  updatedAt: string;
}

export interface RecipeDocument {
  sessionId: string;
  status: ProcessingStatus;
  languageCode: SupportedLanguage;
  draftVersion: number;
  attributionText?: string | null;
  rightsType: RightsType;
  transcriptSpans: TranscriptSpan[];
  frames: Frame[];
  observations: Observation[];
  steps: RecipeStep[];
  unverifiedNotice: string;
}
