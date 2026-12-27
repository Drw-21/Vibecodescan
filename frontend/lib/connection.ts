/** Whether the server answers. Learned from every request, not from the browser's own guess. */
const LAST_KEY = "businessos.last-contact";
const listeners = new Set<() => void>();
let offline = false;
let writtenAt = 0;

export function reportContact(answered: boolean): void {
  const now = Date.now();
  if (answered && now - writtenAt > 30_000) {
    writtenAt = now;
    try {
      localStorage.setItem(LAST_KEY, String(now));
    } catch {
      // Only means that the time limit for selling offline cannot be shown.
    }
  }
  if (offline === !answered) return;
  offline = !answered;
  listeners.forEach((listener) => listener());
}

export const isOffline = () => offline;

/** When the server last answered, or null if it is not known. */
export function lastContact(): Date | null {
  try {
    const value = Number(localStorage.getItem(LAST_KEY));
    return value ? new Date(value) : null;
  } catch {
    return null;
  }
}

export function watchConnection(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
