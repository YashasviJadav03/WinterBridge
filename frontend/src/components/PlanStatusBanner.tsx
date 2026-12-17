import { useEffect, useState } from 'react';
import type { PlanData } from '../types/api';

export function PlanStatusBanner({
  plan,
  isCoordinator,
  onRefresh,
  refreshing,
}: {
  plan?: PlanData;
  isCoordinator: boolean;
  onRefresh: () => void;
  refreshing: boolean;
}) {
  const [updatingSince, setUpdatingSince] = useState<number | null>(null);
  const [stuck, setStuck] = useState(false);

  useEffect(() => {
    if (plan?.status !== 'UPDATING') {
      setUpdatingSince(null);
      setStuck(false);
      return;
    }
    const start = updatingSince ?? Date.now();
    if (updatingSince === null) setUpdatingSince(start);
    const timer = setInterval(() => {
      if (Date.now() - start >= 15000) setStuck(true);
    }, 1000);
    return () => clearInterval(timer);
  }, [plan?.status, updatingSince]);

  if (!plan) return null;

  if (plan.status === 'READY') {
    return (
      <div className="bg-white border border-slate-200 rounded-lg px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-sm">
        <div className="flex items-center gap-2">
          <span className="px-2 py-0.5 rounded bg-emerald-50 text-[#18794E] font-medium">
            Plan READY
          </span>
          <span className="text-slate-600">
            {plan.planId} · Events {plan.basedOnEventCount}/{plan.currentEventCount}
          </span>
        </div>
        {isCoordinator && (
          <button
            type="button"
            onClick={onRefresh}
            disabled={refreshing}
            className="px-3 py-1.5 rounded border border-slate-300 text-sm font-medium hover:bg-slate-50 min-h-[44px]"
          >
            {refreshing ? 'Refreshing...' : 'Refresh plan'}
          </button>
        )}
      </div>
    );
  }

  if (plan.status === 'UPDATING') {
    return (
      <div
        role="status"
        className="bg-[#FEF3C7] border border-amber-300 text-[#B45309] rounded-lg px-4 py-3 flex flex-wrap items-center justify-between gap-2 text-sm"
      >
        <div>
          <span className="font-semibold">
            {stuck
              ? 'Recommendations are temporarily out of date. Try Refresh plan.'
              : 'Updating recommendations after the latest change.'}
          </span>{' '}
          <span>
            (Plan at event {plan.basedOnEventCount}, latest event {plan.currentEventCount})
          </span>
        </div>
        {isCoordinator && (
          <button
            type="button"
            onClick={onRefresh}
            disabled={refreshing}
            className="px-3 py-1.5 rounded bg-[#B45309] text-white font-medium min-h-[44px]"
          >
            {refreshing ? 'Refreshing...' : 'Refresh plan'}
          </button>
        )}
      </div>
    );
  }

  return (
    <div className="bg-white border border-slate-200 rounded-lg px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-sm">
      <span className="text-slate-700">Plan EMPTY — seed or add stock and requests to generate recommendations.</span>
      {isCoordinator && (
        <button
          type="button"
          onClick={onRefresh}
          disabled={refreshing}
          className="px-3 py-1.5 rounded border border-slate-300 text-sm font-medium min-h-[44px]"
        >
          {refreshing ? 'Refreshing...' : 'Refresh plan'}
        </button>
      )}
    </div>
  );
}
