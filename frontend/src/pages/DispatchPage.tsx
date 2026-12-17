import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { api, mapUiErrorMessage } from '../api/client';
import { useAuth } from '../auth/amplify';
import { EventTimeline } from '../components/EventTimeline';
import { Layout } from '../components/Layout';
import { PlanStatusBanner } from '../components/PlanStatusBanner';

const PRIO_LABEL: Record<number, string> = {
  3: 'Urgent (3/3)',
  2: 'High (2/3)',
  1: 'Standard (1/3)',
};

export function DispatchPage() {
  const { role } = useAuth();
  const isCoordinator = role === 'coordinator';
  const qc = useQueryClient();
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const planQ = useQuery({
    queryKey: ['plan'],
    queryFn: api.plan,
    refetchInterval: (q) => (q.state.data?.status === 'UPDATING' ? 2000 : 12000),
  });
  const eventsQ = useQuery({
    queryKey: ['events'],
    queryFn: () => api.events(15),
    enabled: isCoordinator,
    refetchInterval: 12000,
  });

  const refreshM = useMutation({
    mutationFn: api.refreshPlan,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['plan'] }),
  });

  const claimM = useMutation({
    mutationFn: ({ rowId, qty, key }: { rowId: string; qty: number; key: string }) =>
      api.claimDelivery(rowId, qty, key),
    onSuccess: (d) => {
      setErrorMsg(null);
      setNotice(`${d.qty} ${d.item.toLowerCase()}s reserved. Pickup ready.`);
      qc.invalidateQueries({ queryKey: ['plan'] });
      qc.invalidateQueries({ queryKey: ['deliveries'] });
      qc.invalidateQueries({ queryKey: ['overview'] });
    },
    onError: (err) => {
      setNotice(null);
      setErrorMsg(mapUiErrorMessage(err));
      qc.invalidateQueries({ queryKey: ['plan'] });
    },
  });

  const rows = planQ.data?.rows ?? [];
  const unmet = planQ.data?.unmet ?? [];

  return (
    <Layout title="Dispatch recommendations">
      <div className="space-y-6">
        <PlanStatusBanner
          plan={planQ.data}
          isCoordinator={isCoordinator}
          onRefresh={() => refreshM.mutate()}
          refreshing={refreshM.isPending}
        />

        {notice && (
          <div role="status" className="bg-emerald-50 border border-emerald-200 text-[#18794E] px-4 py-3 rounded text-sm font-medium">
            {notice}
          </div>
        )}
        {errorMsg && (
          <div role="alert" className="bg-[#FEE4E2] border border-red-200 text-[#B42318] px-4 py-3 rounded text-sm font-medium">
            {errorMsg}
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <section className="lg:col-span-7 space-y-3" aria-label="Allocation proposals">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-[#182B3A]">Proposals</h2>
              {isCoordinator && (
                <Link to="/network" className="text-sm text-[#245D9C] underline">
                  Edit demand in Network
                </Link>
              )}
            </div>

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
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span
                      className={`text-xs font-semibold px-2 py-0.5 rounded ${
                        row.priority === 3
                          ? 'bg-[#FEF3C7] text-[#B45309]'
                          : 'bg-slate-100 text-[#182B3A]'
                      }`}
                    >
                      {PRIO_LABEL[row.priority]}
                    </span>
                    <span className="text-xs text-slate-600">
                      {row.distanceKm} km straight-line
                    </span>
                  </div>
                  <div className="text-base font-semibold text-[#182B3A]">
                    {row.qty} {row.item} · {row.centerId.toUpperCase()} → {row.shelterId.toUpperCase()}
                  </div>
                  <p className="text-sm text-slate-700">{row.reason}</p>
                  {!isCoordinator && (
                    <button
                      type="button"
                      disabled={claimM.isPending}
                      onClick={() =>
                        claimM.mutate({
                          rowId: row.rowId,
                          qty: row.qty,
                          key: crypto.randomUUID(),
                        })
                      }
                      className="px-4 py-2 rounded bg-[#245D9C] hover:bg-[#1d4b7d] text-white text-sm font-medium min-h-[44px]"
                    >
                      Claim
                    </button>
                  )}
                </article>
              ))
            )}
          </section>

          <aside className="lg:col-span-5 space-y-6">
            <section className="bg-white rounded-lg border border-slate-200 p-4 space-y-2">
              <h2 className="text-base font-semibold text-[#182B3A]">Unmet demand</h2>
              {unmet.length === 0 ? (
                <p className="text-sm text-slate-600">All active requests are covered by proposals.</p>
              ) : (
                <ul className="space-y-2 text-sm">
                  {unmet.map((u) => (
                    <li
                      key={`${u.shelterId}-${u.item}`}
                      className="p-2.5 rounded bg-[#FEF3C7] text-[#B45309] flex justify-between"
                    >
                      <span>
                        {u.shelterId.toUpperCase()} · {u.item}
                      </span>
                      <span className="font-semibold">{u.qty} unmet (P{u.priority})</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            {isCoordinator && (
              <section className="space-y-2">
                <h2 className="text-base font-semibold text-[#182B3A]">Recent events</h2>
                <EventTimeline events={eventsQ.data?.items ?? []} />
              </section>
            )}
          </aside>
        </div>
      </div>
    </Layout>
  );
}
