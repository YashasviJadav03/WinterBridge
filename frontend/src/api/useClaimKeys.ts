import { useRef } from 'react';

/**
 * Generates a fresh UUID per claim intent and reuses it on retries of that same click.
 */
export function useClaimKeys() {
  const keysRef = useRef<Record<string, string>>({});

  const getKey = (rowId: string): string => {
    if (!keysRef.current[rowId]) {
      keysRef.current[rowId] = crypto.randomUUID();
    }
    return keysRef.current[rowId];
  };

  const clearKey = (rowId: string): void => {
    delete keysRef.current[rowId];
  };

  return { getKey, clearKey };
}
