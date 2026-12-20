const ALLOWED_AUDIO_EXTENSIONS = ['.mp3', '.m4a', '.wav', '.ogg', '.webm', '.aac', '.flac'];

export const MAX_AUDIO_FILE_SIZE_MB = 50;
export const MAX_AUDIO_FILE_SIZE_BYTES = MAX_AUDIO_FILE_SIZE_MB * 1024 * 1024;
export const AUDIO_ACCEPT_ATTR =
  'audio/*,.mp3,.m4a,.wav,.ogg,.webm,.aac,.flac';

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function inferAudioContentType(file: File): string {
  if (file.type && file.type.startsWith('audio/')) {
    return file.type;
  }
  const lower = file.name.toLowerCase();
  if (lower.endsWith('.m4a')) return 'audio/mp4';
  if (lower.endsWith('.mp3')) return 'audio/mpeg';
  if (lower.endsWith('.wav')) return 'audio/wav';
  if (lower.endsWith('.ogg')) return 'audio/ogg';
  if (lower.endsWith('.webm')) return 'audio/webm';
  if (lower.endsWith('.aac')) return 'audio/aac';
  if (lower.endsWith('.flac')) return 'audio/flac';
  return 'application/octet-stream';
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

  const lowerName = file.name.toLowerCase();
  const hasAllowedExtension = ALLOWED_AUDIO_EXTENSIONS.some((ext) => lowerName.endsWith(ext));
  const hasAudioMime = file.type.startsWith('audio/');
  if (!hasAudioMime && !hasAllowedExtension) {
    return 'Unsupported file format. Please select an audio file (MP3, M4A, WAV, OGG, WebM, AAC, or FLAC).';
  }
  return null;
}
