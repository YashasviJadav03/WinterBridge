import { useEffect, useRef } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from './client';

/**
 * Polls GET /plan every 2s while UPDATING and backs off to 10s after 15s.
 */
export function usePlanQuery() {
  const updatingSinceRef = useRef<number | null>(null);

  const query = useQuery({
    queryKey: ['plan'],
    queryFn: api.plan,
    refetchInterval: (q) => {
      if (q.state.data?.status !== 'UPDATING') return 12000;
      const start = updatingSinceRef.current ?? Date.now();
      return Date.now() - start >= 15000 ? 10000 : 2000;
    },
  });

  useEffect(() => {
    if (query.data?.status === 'UPDATING') {
      if (updatingSinceRef.current === null) {
        updatingSinceRef.current = Date.now();
      }
    } else {
      updatingSinceRef.current = null;
    }
  }, [query.data?.status]);

  return query;
}
