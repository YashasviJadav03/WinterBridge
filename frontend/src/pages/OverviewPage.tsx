import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, mapUiErrorMessage } from '../api/client';
import { useAuth } from '../auth/amplify';
import { Layout } from '../components/Layout';
import { LedgerBars } from '../components/LedgerBars';
import { NetworkMap } from '../components/NetworkMap';
import { PlanStatusBanner } from '../components/PlanStatusBanner';

export function OverviewPage() {
  const { role } = useAuth();
  const isCoordinator = role === 'coordinator';
  const qc = useQueryClient();

  const overviewQ = useQuery({
    queryKey: ['overview'],
    queryFn: api.overview,
    refetchInterval: 12000,
  });
  const centersQ = useQuery({ queryKey: ['centers'], queryFn: api.centers, refetchInterval: 12000 });
  const sheltersQ = useQuery({ queryKey: ['shelters'], queryFn: api.shelters, refetchInterval: 12000 });
  const deliveriesQ = useQuery({ queryKey: ['deliveries'], queryFn: api.deliveries, refetchInterval: 12000 });
  const planQ = useQuery({
    queryKey: ['plan'],
    queryFn: api.plan,
    refetchInterval: (q) => (q.state.data?.status === 'UPDATING' ? 2000 : 12000),
  });

  const refreshPlanM = useMutation({
    mutationFn: api.refreshPlan,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['plan'] });
      qc.invalidateQueries({ queryKey: ['overview'] });
    },
  });

  const weatherM = useMutation({
    mutationFn: api.refreshWeather,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['shelters'] }),
  });

  const totals = overviewQ.data?.totals;

  return (
    <Layout title="Relief overview">
      <div className="space-y-6">
        <PlanStatusBanner
          plan={planQ.data}
          isCoordinator={isCoordinator}
          onRefresh={() => refreshPlanM.mutate()}
          refreshing={refreshPlanM.isPending}
        />

        {(overviewQ.isError || refreshPlanM.isError || weatherM.isError) && (
          <div role="alert" className="bg-[#FEE4E2] text-[#B42318] px-4 py-3 rounded text-sm">
            {mapUiErrorMessage(overviewQ.error || refreshPlanM.error || weatherM.error)}
          </div>
        )}

        <section aria-label="Inventory summary" className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {[
            { label: 'Available', value: totals?.available ?? '—' },
            { label: 'Active commitments', value: totals?.committed ?? '—' },
            { label: 'Delivered', value: totals?.delivered ?? '—' },
            { label: 'Unassigned need', value: totals?.unassignedNeed ?? '—' },
          ].map((tile) => (
            <div key={tile.label} className="bg-white rounded-lg border border-slate-200 p-4">
              <div className="text-xs font-medium text-slate-600">{tile.label}</div>
              <div className="text-2xl font-semibold text-[#182B3A] mt-1">{tile.value}</div>
            </div>
          ))}
        </section>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <div className="lg:col-span-7 space-y-6">
            <NetworkMap
              centers={centersQ.data ?? []}
              shelters={sheltersQ.data ?? []}
              proposals={planQ.data?.rows ?? []}
              deliveries={deliveriesQ.data ?? []}
            />
          </div>

          <div className="lg:col-span-5 space-y-6">
            <LedgerBars ledger={overviewQ.data?.ledger ?? []} />

            <section className="bg-white rounded-lg border border-slate-200 p-4 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-base font-semibold text-[#182B3A]">
                  Urgent requests & forecast
                </h2>
                {isCoordinator && (
                  <button
                    type="button"
                    onClick={() => weatherM.mutate()}
                    disabled={weatherM.isPending}
                    className="px-3 py-1.5 rounded border border-slate-300 text-xs font-medium min-h-[44px]"
                  >
                    {weatherM.isPending ? 'Fetching...' : 'Refresh forecast'}
                  </button>
                )}
              </div>

              {(sheltersQ.data ?? []).map((s) => (
                <div key={s.id} className="p-3 rounded border border-slate-200 bg-slate-50 space-y-1 text-sm">
                  <div className="flex flex-wrap justify-between gap-2">
                    <span className="font-semibold">{s.name}</span>
                    {s.weather && (
                      <span className="text-xs px-2 py-0.5 rounded bg-[#FEF3C7] text-[#B45309]">
                        Tonight low {s.weather.lowC} °C · Open-Meteo (suggests P{s.weather.suggestedPriority})
                      </span>
                    )}
                  </div>
                  {s.requests.map((r) => (
                    <div key={`${s.id}-${r.item}`} className="text-xs text-slate-700 flex justify-between">
                      <span>
                        {r.item}: {r.outstanding} unmet / {r.requested} requested
                      </span>
                      <span className="font-medium">Priority {r.priority}/3</span>
                    </div>
                  ))}
                </div>
              ))}
            </section>
          </div>
        </div>
      </div>
    </Layout>
  );
}
