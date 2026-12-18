import { ErrorCode, ProcessingStatus } from "./enums";

export const ALLOWED_TRANSITIONS: Record<ProcessingStatus, readonly ProcessingStatus[]> = {
  [ProcessingStatus.CREATED]: [ProcessingStatus.UPLOADING, ProcessingStatus.DELETING],
  [ProcessingStatus.UPLOADING]: [
    ProcessingStatus.UPLOADING,
    ProcessingStatus.READY_TO_PROCESS,
    ProcessingStatus.DELETING,
  ],
  [ProcessingStatus.READY_TO_PROCESS]: [
    ProcessingStatus.TRANSCRIBING,
    ProcessingStatus.ANALYZING,
    ProcessingStatus.FAILED_TRANSCRIPTION,
    ProcessingStatus.DELETING,
  ],
  [ProcessingStatus.TRANSCRIBING]: [
    ProcessingStatus.TRANSCRIBED,
    ProcessingStatus.FAILED_TRANSCRIPTION,
    ProcessingStatus.DELETING,
  ],
  [ProcessingStatus.TRANSCRIBED]: [
    ProcessingStatus.ANALYZING,
    ProcessingStatus.FAILED_ANALYSIS,
    ProcessingStatus.DELETING,
  ],
  [ProcessingStatus.ANALYZING]: [
    ProcessingStatus.DRAFT_READY,
    ProcessingStatus.REVIEW_REQUIRED,
    ProcessingStatus.APPROVED,
    ProcessingStatus.FAILED_ANALYSIS,
    ProcessingStatus.DELETING,
  ],
  [ProcessingStatus.DRAFT_READY]: [
    ProcessingStatus.REVIEW_REQUIRED,
    ProcessingStatus.APPROVED,
    ProcessingStatus.ANALYZING,
    ProcessingStatus.DELETING,
  ],
  [ProcessingStatus.REVIEW_REQUIRED]: [
    ProcessingStatus.DRAFT_READY,
    ProcessingStatus.REVIEW_REQUIRED,
    ProcessingStatus.APPROVED,
    ProcessingStatus.ANALYZING,
    ProcessingStatus.DELETING,
  ],
  [ProcessingStatus.APPROVED]: [
    ProcessingStatus.REVIEW_REQUIRED,
    ProcessingStatus.APPROVED,
    ProcessingStatus.EXPORTED,
    ProcessingStatus.DELETING,
  ],
  [ProcessingStatus.EXPORTED]: [
    ProcessingStatus.APPROVED,
    ProcessingStatus.REVIEW_REQUIRED,
    ProcessingStatus.EXPORTED,
    ProcessingStatus.DELETING,
  ],
  [ProcessingStatus.FAILED_TRANSCRIPTION]: [
    ProcessingStatus.TRANSCRIBING,
    ProcessingStatus.READY_TO_PROCESS,
    ProcessingStatus.DELETING,
  ],
  [ProcessingStatus.FAILED_ANALYSIS]: [
    ProcessingStatus.ANALYZING,
    ProcessingStatus.TRANSCRIBED,
    ProcessingStatus.DELETING,
  ],
  [ProcessingStatus.DELETING]: [
    ProcessingStatus.DELETED,
    ProcessingStatus.CLEANUP_RETRY,
  ],
  [ProcessingStatus.CLEANUP_RETRY]: [
    ProcessingStatus.DELETING,
    ProcessingStatus.DELETED,
    ProcessingStatus.CLEANUP_RETRY,
  ],
  [ProcessingStatus.DELETED]: [],
};

export const STAGE_PROGRESS_MAP: Record<ProcessingStatus, number> = {
  [ProcessingStatus.CREATED]: 5,
  [ProcessingStatus.UPLOADING]: 15,
  [ProcessingStatus.READY_TO_PROCESS]: 25,
  [ProcessingStatus.TRANSCRIBING]: 45,
  [ProcessingStatus.TRANSCRIBED]: 60,
  [ProcessingStatus.ANALYZING]: 80,
  [ProcessingStatus.DRAFT_READY]: 90,
  [ProcessingStatus.REVIEW_REQUIRED]: 90,
  [ProcessingStatus.APPROVED]: 95,
  [ProcessingStatus.EXPORTED]: 100,
  [ProcessingStatus.FAILED_TRANSCRIPTION]: 45,
  [ProcessingStatus.FAILED_ANALYSIS]: 80,
  [ProcessingStatus.DELETING]: 0,
  [ProcessingStatus.DELETED]: 0,
  [ProcessingStatus.CLEANUP_RETRY]: 0,
};

export const RETRYABLE_ERROR_CODES: ReadonlySet<ErrorCode> = new Set([
  ErrorCode.MALFORMED_MODEL_OUTPUT,
  ErrorCode.TRANSCRIBE_FAILED,
  ErrorCode.BEDROCK_THROTTLED,
  ErrorCode.UPSTREAM_TIMEOUT,
  ErrorCode.CLEANUP_FAILED,
]);

export function canTransition(current: ProcessingStatus, target: ProcessingStatus): boolean {
  return ALLOWED_TRANSITIONS[current].includes(target);
}
