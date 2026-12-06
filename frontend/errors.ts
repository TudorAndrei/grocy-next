/** The server could not be reached (no route, timeout, blocked origin). */
export class Unreachable extends Error {}

export function message(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
