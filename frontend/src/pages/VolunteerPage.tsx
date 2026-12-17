import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiClientError, api, mapUiErrorMessage } from '../api/client';
import { useClaimKeys } from '../api/useClaimKeys';
import { usePlanQuery } from '../api/usePlanQuery';
import { Layout } from '../components/Layout';
import { PlanStatusBanner } from '../components/PlanStatusBanner';

export function VolunteerPage() {
  const qc = useQueryClient();
  const { getKey, clearKey } = useClaimKeys();
  const [tab, setTab] = useState<'available' | 'mine'>('available');
  const [notice, setNotice] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);
  const [confirmCancelId, setConfirmCancelId] = useState<string | null>(null);

  const planQ = usePlanQuery();
  const deliveriesQ = useQuery({
    queryKey: ['deliveries'],
    queryFn: api.deliveries,
    refetchInterval: 10000,
  });

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ['plan'] });
    qc.invalidateQueries({ queryKey: ['deliveries'] });
    qc.invalidateQueries({ queryKey: ['overview'] });
  };

  const claimM = useMutation({
    mutationFn: ({ rowId, qty, key }: { rowId: string; qty: number; key: string }) =>
      api.claimDelivery(rowId, qty, key),
    onSuccess: (d, vars) => {
      clearKey(vars.rowId);
      setErrMsg(null);
      setNotice(`${d.qty} ${d.item.toLowerCase()}s reserved. Pickup ready.`);
      setTab('mine');
      invalidate();
    },
    onError: (e, vars) => {
      if (e instanceof ApiClientError && e.status === 409) {
        clearKey(vars.rowId);
      }
      setNotice(null);
      setErrorAndRefresh(e);
    },
  });

  const setErrorAndRefresh = (e: unknown) => {
    setErrMsg(mapUiErrorMessage(e));
    invalidate();
  };

  const pickupM = useMutation({
    mutationFn: api.pickupDelivery,
    onSuccess: () => {
      setErrMsg(null);
      setNotice('Marked picked up.');
      invalidate();
    },
    onError: setErrorAndRefresh,
  });

  const completeM = useMutation({
    mutationFn: api.completeDelivery,
    onSuccess: () => {
      setErrMsg(null);
      setNotice('Delivery completed.');
      invalidate();
    },
    onError: setErrorAndRefresh,
  });

  const cancelM = useMutation({
    mutationFn: (id: string) => api.cancelDelivery(id),
    onSuccess: () => {
      setErrMsg(null);
      setConfirmCancelId(null);
      setNotice('Reservation released. Recalculating recommendations.');
      invalidate();
    },
    onError: setErrorAndRefresh,
  });

  const rows = planQ.data?.rows ?? [];
  const myDeliveries = deliveriesQ.data ?? [];

  return (
    <Layout title="Volunteer pickups">
      <div className="space-y-4 max-w-2xl mx-auto">
        <PlanStatusBanner
          plan={planQ.data}
          isCoordinator={false}
          onRefresh={() => {}}
          refreshing={false}
        />

        <div className="grid grid-cols-2 gap-2" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'available'}
            onClick={() => setTab('available')}
            className={`py-2.5 rounded text-sm font-medium min-h-[44px] ${
              tab === 'available' ? 'bg-[#245D9C] text-white' : 'bg-white border border-slate-300'
            }`}
          >
            Available ({rows.length})
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'mine'}
            onClick={() => setTab('mine')}
            className={`py-2.5 rounded text-sm font-medium min-h-[44px] ${
              tab === 'mine' ? 'bg-[#245D9C] text-white' : 'bg-white border border-slate-300'
            }`}
          >
            My deliveries ({myDeliveries.length})
          </button>
        </div>

        {notice && (
          <div role="status" className="bg-emerald-50 border border-emerald-200 text-[#18794E] px-4 py-3 rounded text-sm">
            {notice}
          </div>
        )}
        {errMsg && (
          <div role="alert" className="bg-[#FEE4E2] border border-red-200 text-[#B42318] px-4 py-3 rounded text-sm">
            {errMsg}
          </div>
        )}

        {tab === 'available' ? (
          <div className="space-y-3">
            {rows.length === 0 ? (
              <div className="bg-white rounded-lg border border-slate-200 p-4 text-sm text-slate-600">
                No matching supplies available. Unmet need remains visible.
              </div>
            ) : (
              rows.map((row) => (
                <article
                  key={row.rowId}
                  className="bg-white rounded-lg border border-slate-200 p-4 space-y-2"
                >
                  <div className="flex justify-between text-xs text-slate-600">
                    <span>Priority {row.priority}/3</span>
                    <span>{row.distanceKm} km straight-line</span>
                  </div>
                  <div className="text-base font-semibold">
                    {row.qty} {row.item}
                  </div>
                  <div className="text-sm text-slate-700">
                    Pickup {row.centerId.toUpperCase()} → Deliver to {row.shelterId.toUpperCase()}
                  </div>
                  <div className="text-xs text-slate-600">{row.reason}</div>
                  <button
                    type="button"
                    disabled={claimM.isPending}
                    onClick={() =>
                      claimM.mutate({
                        rowId: row.rowId,
                        qty: row.qty,
                        key: getKey(row.rowId),
                      })
                    }
                    className="w-full py-2.5 rounded bg-[#245D9C] text-white font-medium text-sm min-h-[44px]"
                  >
                    Claim
                  </button>
                </article>
              ))
            )}
          </div>
        ) : (
          <div className="space-y-3">
            {myDeliveries.length === 0 ? (
              <div className="bg-white rounded-lg border border-slate-200 p-4 text-sm text-slate-600">
                No deliveries claimed yet.
              </div>
            ) : (
              myDeliveries.map((d) => (
                <article
                  key={d.id}
                  className="bg-white rounded-lg border border-slate-200 p-4 space-y-2"
                >
                  <div className="flex justify-between items-center text-xs">
                    <span className="font-mono text-slate-600">{d.id}</span>
                    <span className="px-2 py-0.5 rounded bg-slate-100 font-semibold">
                      {d.status}
                    </span>
                  </div>
                  <div className="text-base font-semibold">
                    {d.qty} {d.item} · {d.centerId.toUpperCase()} → {d.shelterId.toUpperCase()}
                  </div>
                  {d.redirectedFrom && (
                    <div className="text-xs text-[#245D9C]">
                      Redirected from {d.redirectedFrom.toUpperCase()}
                    </div>
                  )}
                  {d.status === 'CANCELLED' && d.cancelReason === 'DEMAND_REDUCED' && (
                    <div role="status" className="text-sm bg-[#FEF3C7] text-[#B45309] p-2.5 rounded font-medium">
                      Released because the shelter&apos;s need changed.
                    </div>
                  )}

                  {d.status === 'CLAIMED' && (
                    <div className="space-y-2 pt-1">
                      <button
                        type="button"
                        disabled={pickupM.isPending}
                        onClick={() => pickupM.mutate(d.id)}
                        className="w-full py-2.5 rounded bg-[#245D9C] text-white font-medium text-sm min-h-[44px]"
                      >
                        Pick up
                      </button>
                      {confirmCancelId === d.id ? (
                        <div className="flex gap-2">
                          <button
                            type="button"
                            disabled={cancelM.isPending}
                            onClick={() => cancelM.mutate(d.id)}
                            className="flex-1 py-2 rounded bg-[#B42318] text-white text-sm font-medium min-h-[44px]"
                          >
                            Confirm cancel
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirmCancelId(null)}
                            className="flex-1 py-2 rounded border border-slate-300 text-sm min-h-[44px]"
                          >
                            Keep
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          onClick={() => setConfirmCancelId(d.id)}
                          className="w-full py-2 rounded border border-slate-300 text-sm text-[#B42318] min-h-[44px]"
                        >
                          Cancel reservation
                        </button>
                      )}
                    </div>
                  )}

                  {d.status === 'PICKED_UP' && (
                    <button
                      type="button"
                      disabled={completeM.isPending}
                      onClick={() => completeM.mutate(d.id)}
                      className="w-full py-2.5 rounded bg-[#18794E] text-white font-medium text-sm min-h-[44px]"
                    >
                      Mark delivered
                    </button>
                  )}
                </article>
              ))
            )}
          </div>
        )}
      </div>
    </Layout>
  );
}
