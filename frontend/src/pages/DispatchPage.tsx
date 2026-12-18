import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { ApiClientError, api, mapUiErrorMessage } from '../api/client';
import { useClaimKeys } from '../api/useClaimKeys';
import { usePlanQuery } from '../api/usePlanQuery';
import { useAuth } from '../auth/amplify';
import { EventTimeline } from '../components/EventTimeline';
import { Layout } from '../components/Layout';
import { PlanStatusBanner } from '../components/PlanStatusBanner';
import type { PlanRow } from '../types/api';

const PRIO_GROUPS: Array<{ priority: 3 | 2 | 1; label: string }> = [
  { priority: 3, label: 'Urgent (3/3)' },
  { priority: 2, label: 'High (2/3)' },
  { priority: 1, label: 'Standard (1/3)' },
];

export function DispatchPage() {
  const { role } = useAuth();
  const isCoordinator = role === 'coordinator';
  const isVolunteer = role === 'volunteer';
  const canReadEvents = role === 'coordinator' || role === 'viewer';
  const qc = useQueryClient();
  const { getKey, clearKey } = useClaimKeys();
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [selectedRow, setSelectedRow] = useState<PlanRow | null>(null);

  const planQ = usePlanQuery();
  const eventsQ = useQuery({
    queryKey: ['events'],
    queryFn: () => api.events(15),
    enabled: canReadEvents,
    refetchInterval: 12000,
  });

  const refreshM = useMutation({
    mutationFn: api.refreshPlan,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['plan'] }),
  });

  const claimM = useMutation({
    mutationFn: ({ rowId, qty, key }: { rowId: string; qty: number; key: string }) =>
      api.claimDelivery(rowId, qty, key),
    onSuccess: (d, vars) => {
      clearKey(vars.rowId);
      setErrorMsg(null);
      setNotice(`${d.qty} ${d.item.toLowerCase()}s reserved. Pickup ready.`);
      qc.invalidateQueries({ queryKey: ['plan'] });
      qc.invalidateQueries({ queryKey: ['deliveries'] });
      qc.invalidateQueries({ queryKey: ['overview'] });
    },
    onError: (err, vars) => {
      if (err instanceof ApiClientError && err.status === 409) {
        clearKey(vars.rowId);
      }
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
          <div role="alert" className="bg-[#FEE4E2] border border-red-200 text-[#B42318] px-4 py-3 rounded text-sm font-medium flex items-center justify-between gap-2">
            <span>{errorMsg}</span>
            <button
              type="button"
              onClick={() => planQ.refetch()}
              className="px-3 py-1 rounded border border-[#B42318] text-xs"
            >
              Retry
            </button>
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <section className="lg:col-span-7 space-y-4" aria-label="Allocation proposals">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-[#182B3A]">Proposals by priority</h2>
              {isCoordinator && (
                <Link to="/network" className="text-sm text-[#245D9C] underline">
                  Edit demand in Network
                </Link>
              )}
            </div>

            {planQ.isLoading ? (
              <div className="space-y-3">
                <div className="h-24 bg-white rounded-lg border border-slate-200 animate-pulse" />
                <div className="h-24 bg-white rounded-lg border border-slate-200 animate-pulse" />
              </div>
            ) : rows.length === 0 ? (
              <div className="bg-white rounded-lg border border-slate-200 p-4 text-sm text-slate-600">
                No matching supplies available. Unmet need remains visible.
              </div>
            ) : (
              PRIO_GROUPS.map((group) => {
                const groupRows = rows.filter((r) => r.priority === group.priority);
                if (groupRows.length === 0) return null;
                return (
                  <div key={group.priority} className="space-y-2">
                    <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-600">
                      {group.label} ({groupRows.length})
                    </h3>
                    {groupRows.map((row) => (
                      <article
                        key={row.rowId}
                        onClick={() => setSelectedRow(row)}
                        className={`bg-white rounded-lg border p-4 space-y-2 cursor-pointer ${
                          selectedRow?.rowId === row.rowId
                            ? 'border-[#2563EB] ring-1 ring-[#2563EB]'
                            : 'border-slate-200'
                        }`}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span
                            className={`text-xs font-semibold px-2 py-0.5 rounded ${
                              row.priority === 3
                                ? 'bg-[#FEF3C7] text-[#B45309]'
                                : 'bg-slate-100 text-[#182B3A]'
                            }`}
                          >
                            {group.label}
                          </span>
                          <span className="text-xs text-slate-600">
                            {row.distanceKm} km straight-line
                          </span>
                        </div>
                        <div className="text-base font-semibold text-[#182B3A]">
                          {row.qty} {row.item} · {row.centerId.toUpperCase()} → {row.shelterId.toUpperCase()}
                        </div>
                        <p className="text-sm text-slate-700">{row.reason}</p>
                        {isVolunteer && (
                          <button
                            type="button"
                            disabled={claimM.isPending}
                            onClick={(e) => {
                              e.stopPropagation();
                              claimM.mutate({
                                rowId: row.rowId,
                                qty: row.qty,
                                key: getKey(row.rowId),
                              });
                            }}
                            className="px-4 py-2 rounded bg-[#245D9C] hover:bg-[#1d4b7d] text-white text-sm font-medium min-h-[44px]"
                          >
                            Claim
                          </button>
                        )}
                      </article>
                    ))}
                  </div>
                );
              })
            )}
          </section>

          <aside className="lg:col-span-5 space-y-6">
            {selectedRow && (
              <section className="bg-white rounded-lg border border-slate-200 p-4 space-y-2 text-sm">
                <h2 className="text-base font-semibold text-[#182B3A]">Allocation detail</h2>
                <div className="font-mono text-xs text-slate-600">{selectedRow.rowId}</div>
                <div>
                  <strong>Route:</strong> {selectedRow.centerId.toUpperCase()} → {selectedRow.shelterId.toUpperCase()} ({selectedRow.distanceKm} km straight-line)
                </div>
                <div>
                  <strong>Supply:</strong> {selectedRow.qty} {selectedRow.item}
                </div>
                <div>
                  <strong>Why chosen:</strong> {selectedRow.reason}
                </div>
              </section>
            )}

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

            {canReadEvents && (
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
