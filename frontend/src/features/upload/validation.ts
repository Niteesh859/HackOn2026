import {
  ACCEPTED_AUDIO_CONTENT_TYPES,
  MAX_AUDIO_FILE_SIZE_BYTES,
  type AcceptedAudioContentType,
} from '../../types/recipe';

/** Backend A accepts exactly these four types and 1–26,214,400 bytes. */
export const MAX_AUDIO_FILE_SIZE_MB = 25;
export const AUDIO_ACCEPT_ATTR = 'audio/mpeg,audio/wav,audio/mp4,audio/webm,.mp3,.wav,.m4a,.mp4,.webm';

export { MAX_AUDIO_FILE_SIZE_BYTES };

const MIME_ALIASES: Record<string, AcceptedAudioContentType> = {
  'audio/x-m4a': 'audio/mp4',
  'audio/m4a': 'audio/mp4',
  'audio/mp3': 'audio/mpeg',
  'audio/x-mpeg': 'audio/mpeg',
  'audio/x-wav': 'audio/wav',
  'audio/wave': 'audio/wav',
  'audio/vnd.wave': 'audio/wav',
  'audio/x-pn-wav': 'audio/wav',
};

const EXTENSION_TYPES: readonly [string, AcceptedAudioContentType][] = [
  ['.mp3', 'audio/mpeg'],
  ['.m4a', 'audio/mp4'],
  ['.mp4', 'audio/mp4'],
  ['.wav', 'audio/wav'],
  ['.webm', 'audio/webm'],
];

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/**
 * Maps a browser File to one of the four MIME values Backend A accepts.
 * Strips codec parameters (`audio/webm;codecs=opus` → `audio/webm`) and handles
 * common aliases (`audio/x-m4a` → `audio/mp4`). Falls back to the extension only
 * when the browser gave no MIME type, so an explicit unsupported type (ogg, aac,
 * flac) is never smuggled through.
 */
export function normalizeAudioContentType(file: File): AcceptedAudioContentType | null {
  const base = (file.type || '').split(';')[0].trim().toLowerCase();
  if ((ACCEPTED_AUDIO_CONTENT_TYPES as readonly string[]).includes(base)) {
    return base as AcceptedAudioContentType;
  }
  if (MIME_ALIASES[base]) return MIME_ALIASES[base];
  if (base) return null;

  const lowerName = file.name.toLowerCase();
  const match = EXTENSION_TYPES.find(([extension]) => lowerName.endsWith(extension));
  return match ? match[1] : null;
}

/** @deprecated Use `normalizeAudioContentType`. */
export function inferAudioContentType(file: File): AcceptedAudioContentType | null {
  return normalizeAudioContentType(file);
}

export function validateAudioFile(file: File | null): string | null {
  if (!file) {
    return 'Please choose an audio recording.';
  }
  if (file.size === 0) {
    return 'That file appears to be empty. Please choose a valid recording.';
  }
  if (file.size > MAX_AUDIO_FILE_SIZE_BYTES) {
    return `File is too large (${formatFileSize(file.size)}). Maximum size is ${MAX_AUDIO_FILE_SIZE_MB} MB.`;
  }
  if (!normalizeAudioContentType(file)) {
    return 'Unsupported audio format. Use MP3, M4A/MP4, WAV, or WebM.';
  }
  return null;
}
