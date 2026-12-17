import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, mapUiErrorMessage } from '../api/client';
import { Layout } from '../components/Layout';
import type { ItemType } from '../types/api';

export function NetworkPage() {
  const qc = useQueryClient();
  const [tab, setTab] = useState<'centers' | 'shelters'>('centers');
  const [msg, setMsg] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  // Create centre form
  const [cName, setCName] = useState('');
  const [cLat, setCLat] = useState('23.2200');
  const [cLon, setCLon] = useState('72.6500');

  // Add stock form
  const [stockCenter, setStockCenter] = useState('c01');
  const [stockItem, setStockItem] = useState<ItemType>('BLANKET');
  const [stockQty, setStockQty] = useState('50');

  // Create shelter form
  const [sName, setSName] = useState('');
  const [sLat, setSLat] = useState('23.2100');
  const [sLon, setSLon] = useState('72.6600');

  // Edit request form
  const [reqShelter, setReqShelter] = useState('s01');
  const [reqItem, setReqItem] = useState<ItemType>('BLANKET');
  const [reqQty, setReqQty] = useState('50');
  const [reqPrio, setReqPrio] = useState<1 | 2 | 3>(3);
  const [reqVersion, setReqVersion] = useState('0');

  // Redirect form
  const [redirectTo, setRedirectTo] = useState<Record<string, string>>({});

  const centersQ = useQuery({ queryKey: ['centers'], queryFn: api.centers });
  const sheltersQ = useQuery({ queryKey: ['shelters'], queryFn: api.shelters });
  const deliveriesQ = useQuery({ queryKey: ['deliveries'], queryFn: api.deliveries });

  const invalidateAll = () => {
    qc.invalidateQueries({ queryKey: ['centers'] });
    qc.invalidateQueries({ queryKey: ['shelters'] });
    qc.invalidateQueries({ queryKey: ['overview'] });
    qc.invalidateQueries({ queryKey: ['plan'] });
    qc.invalidateQueries({ queryKey: ['deliveries'] });
  };

  const createCenterM = useMutation({
    mutationFn: api.createCenter,
    onSuccess: (c) => {
      setErrMsg(null);
      setMsg(`Centre ${c.id} created.`);
      setCName('');
      invalidateAll();
    },
    onError: (e) => setErrMsg(mapUiErrorMessage(e)),
  });

  const addStockM = useMutation({
    mutationFn: ({ cid, item, quantity }: { cid: string; item: ItemType; quantity: number }) =>
      api.addStock(cid, { item, quantity }),
    onSuccess: (s) => {
      setErrMsg(null);
      setMsg(`Stock updated: ${s.centerId} ${s.item} available=${s.available}.`);
      invalidateAll();
    },
    onError: (e) => setErrMsg(mapUiErrorMessage(e)),
  });

  const createShelterM = useMutation({
    mutationFn: api.createShelter,
    onSuccess: (s) => {
      setErrMsg(null);
      setMsg(`Shelter ${s.id} created.`);
      setSName('');
      invalidateAll();
    },
    onError: (e) => setErrMsg(mapUiErrorMessage(e)),
  });

  const upsertReqM = useMutation({
    mutationFn: ({
      sid,
      item,
      requested,
      priority,
      expectedVersion,
    }: {
      sid: string;
      item: ItemType;
      requested: number;
      priority: 1 | 2 | 3;
      expectedVersion: number;
    }) => api.upsertRequest(sid, item, { requested, priority, expectedVersion }),
    onSuccess: (r) => {
      setErrMsg(null);
      setMsg(`Request updated: ${r.shelterId} ${r.item} requested=${r.requested} (v${r.version}).`);
      setReqVersion(String(r.version));
      invalidateAll();
    },
    onError: (e) => setErrMsg(mapUiErrorMessage(e)),
  });

  const redirectM = useMutation({
    mutationFn: ({ id, toShelterId }: { id: string; toShelterId: string }) =>
      api.redirectDelivery(id, toShelterId),
    onSuccess: (d) => {
      setErrMsg(null);
      setMsg(`Delivery ${d.id} redirected to ${d.shelterId}.`);
      invalidateAll();
    },
    onError: (e) => setErrMsg(mapUiErrorMessage(e)),
  });

  const pickedUpDeliveries = (deliveriesQ.data ?? []).filter((d) => d.status === 'PICKED_UP');

  // Compute live release preview for the selected shelter/item request edit
  const currentShelter = (sheltersQ.data ?? []).find((s) => s.id === reqShelter);
  const currentReq = currentShelter?.requests.find((r) => r.item === reqItem);
  const parsedReqQty = Number(reqQty);
  const matchingDeliveries = (deliveriesQ.data ?? []).filter(
    (d) => d.shelterId === reqShelter && d.item === reqItem,
  );
  const matchingClaimed = matchingDeliveries
    .filter((d) => d.status === 'CLAIMED')
    .sort((a, b) => b.createdAt.localeCompare(a.createdAt));
  const matchingPickedUp = matchingDeliveries.filter((d) => d.status === 'PICKED_UP');

  let previewReleases: typeof matchingClaimed = [];
  let previewBlockedByPickedUp = false;
  let previewBelowDelivered = false;
  if (currentReq && Number.isFinite(parsedReqQty) && parsedReqQty >= 0) {
    if (parsedReqQty < currentReq.delivered) {
      previewBelowDelivered = true;
    } else if (parsedReqQty < currentReq.committed + currentReq.delivered) {
      let releasedQty = 0;
      for (const d of matchingClaimed) {
        if (currentReq.committed - releasedQty + currentReq.delivered <= parsedReqQty) break;
        previewReleases.push(d);
        releasedQty += d.qty;
      }
      if (currentReq.committed - releasedQty + currentReq.delivered > parsedReqQty) {
        previewBlockedByPickedUp = true;
      }
    }
  }

  return (
    <Layout title="Network & demand">
      <div className="space-y-6">
        <div className="flex gap-2" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'centers'}
            onClick={() => setTab('centers')}
            className={`px-4 py-2 rounded text-sm font-medium min-h-[44px] ${
              tab === 'centers' ? 'bg-[#245D9C] text-white' : 'bg-white border border-slate-300'
            }`}
          >
            Centres & stock
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'shelters'}
            onClick={() => setTab('shelters')}
            className={`px-4 py-2 rounded text-sm font-medium min-h-[44px] ${
              tab === 'shelters' ? 'bg-[#245D9C] text-white' : 'bg-white border border-slate-300'
            }`}
          >
            Shelters, requests & redirect
          </button>
        </div>

        {msg && (
          <div role="status" className="bg-emerald-50 border border-emerald-200 text-[#18794E] px-4 py-3 rounded text-sm">
            {msg}
          </div>
        )}
        {errMsg && (
          <div role="alert" className="bg-[#FEE4E2] border border-red-200 text-[#B42318] px-4 py-3 rounded text-sm">
            {errMsg}
          </div>
        )}

        {tab === 'centers' ? (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <form
              onSubmit={(e: FormEvent) => {
                e.preventDefault();
                createCenterM.mutate({ name: cName, lat: Number(cLat), lon: Number(cLon) });
              }}
              className="bg-white rounded-lg border border-slate-200 p-4 space-y-3"
            >
              <h2 className="font-semibold">Register collection centre</h2>
              <input
                placeholder="Centre name"
                value={cName}
                onChange={(e) => setCName(e.target.value)}
                required
                className="w-full px-3 py-2 border border-slate-300 rounded text-sm min-h-[44px]"
              />
              <div className="grid grid-cols-2 gap-2">
                <input
                  value={cLat}
                  onChange={(e) => setCLat(e.target.value)}
                  placeholder="Lat"
                  className="px-3 py-2 border border-slate-300 rounded text-sm min-h-[44px]"
                />
                <input
                  value={cLon}
                  onChange={(e) => setCLon(e.target.value)}
                  placeholder="Lon"
                  className="px-3 py-2 border border-slate-300 rounded text-sm min-h-[44px]"
                />
              </div>
              <button
                type="submit"
                disabled={createCenterM.isPending}
                className="px-4 py-2 rounded bg-[#245D9C] text-white text-sm font-medium min-h-[44px]"
              >
                Create centre
              </button>
            </form>

            <form
              onSubmit={(e: FormEvent) => {
                e.preventDefault();
                addStockM.mutate({
                  cid: stockCenter,
                  item: stockItem,
                  quantity: Number(stockQty),
                });
              }}
              className="bg-white rounded-lg border border-slate-200 p-4 space-y-3"
            >
              <h2 className="font-semibold">Add stock</h2>
              <select
                value={stockCenter}
                onChange={(e) => setStockCenter(e.target.value)}
                className="w-full px-3 py-2 border border-slate-300 rounded text-sm min-h-[44px]"
              >
                {(centersQ.data ?? []).map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.id} — {c.name}
                  </option>
                ))}
              </select>
              <div className="grid grid-cols-2 gap-2">
                <select
                  value={stockItem}
                  onChange={(e) => setStockItem(e.target.value as ItemType)}
                  className="px-3 py-2 border border-slate-300 rounded text-sm min-h-[44px]"
                >
                  <option value="BLANKET">BLANKET</option>
                  <option value="JACKET">JACKET</option>
                </select>
                <input
                  type="number"
                  min={1}
                  max={10000}
                  value={stockQty}
                  onChange={(e) => setStockQty(e.target.value)}
                  className="px-3 py-2 border border-slate-300 rounded text-sm min-h-[44px]"
                />
              </div>
              <button
                type="submit"
                disabled={addStockM.isPending}
                className="px-4 py-2 rounded bg-[#245D9C] text-white text-sm font-medium min-h-[44px]"
              >
                Add stock
              </button>
            </form>
          </div>
        ) : (
          <div className="space-y-6">
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <form
                onSubmit={(e: FormEvent) => {
                  e.preventDefault();
                  createShelterM.mutate({ name: sName, lat: Number(sLat), lon: Number(sLon) });
                }}
                className="bg-white rounded-lg border border-slate-200 p-4 space-y-3"
              >
                <h2 className="font-semibold">Register shelter</h2>
                <input
                  placeholder="Shelter name"
                  value={sName}
                  onChange={(e) => setSName(e.target.value)}
                  required
                  className="w-full px-3 py-2 border border-slate-300 rounded text-sm min-h-[44px]"
                />
                <div className="grid grid-cols-2 gap-2">
                  <input
                    value={sLat}
                    onChange={(e) => setSLat(e.target.value)}
                    placeholder="Lat"
                    className="px-3 py-2 border border-slate-300 rounded text-sm min-h-[44px]"
                  />
                  <input
                    value={sLon}
                    onChange={(e) => setSLon(e.target.value)}
                    placeholder="Lon"
                    className="px-3 py-2 border border-slate-300 rounded text-sm min-h-[44px]"
                  />
                </div>
                <button
                  type="submit"
                  disabled={createShelterM.isPending}
                  className="px-4 py-2 rounded bg-[#245D9C] text-white text-sm font-medium min-h-[44px]"
                >
                  Create shelter
                </button>
              </form>

              <form
                onSubmit={(e: FormEvent) => {
                  e.preventDefault();
                  upsertReqM.mutate({
                    sid: reqShelter,
                    item: reqItem,
                    requested: Number(reqQty),
                    priority: reqPrio,
                    expectedVersion: Number(reqVersion),
                  });
                }}
                className="bg-white rounded-lg border border-slate-200 p-4 space-y-3"
              >
                <h2 className="font-semibold">Create or edit shelter request</h2>
                <div className="grid grid-cols-2 gap-2">
                  <select
                    value={reqShelter}
                    onChange={(e) => {
                      const sid = e.target.value;
                      setReqShelter(sid);
                      const sh = (sheltersQ.data ?? []).find((x) => x.id === sid);
                      const rq = sh?.requests.find((r) => r.item === reqItem);
                      setReqVersion(String(rq?.version ?? 0));
                      if (rq) {
                        setReqQty(String(rq.requested));
                        setReqPrio(rq.priority);
                      }
                    }}
                    className="px-3 py-2 border border-slate-300 rounded text-sm min-h-[44px]"
                  >
                    {(sheltersQ.data ?? []).map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.id} — {s.name}
                      </option>
                    ))}
                  </select>
                  <select
                    value={reqItem}
                    onChange={(e) => setReqItem(e.target.value as ItemType)}
                    className="px-3 py-2 border border-slate-300 rounded text-sm min-h-[44px]"
                  >
                    <option value="BLANKET">BLANKET</option>
                    <option value="JACKET">JACKET</option>
                  </select>
                </div>
                <div className="grid grid-cols-3 gap-2">
                  <input
                    type="number"
                    min={0}
                    max={10000}
                    value={reqQty}
                    onChange={(e) => setReqQty(e.target.value)}
                    aria-label="Requested quantity"
                    className="px-3 py-2 border border-slate-300 rounded text-sm min-h-[44px]"
                  />
                  <select
                    value={reqPrio}
                    onChange={(e) => setReqPrio(Number(e.target.value) as 1 | 2 | 3)}
                    aria-label="Priority"
                    className="px-3 py-2 border border-slate-300 rounded text-sm min-h-[44px]"
                  >
                    <option value={3}>3 Urgent</option>
                    <option value={2}>2 High</option>
                    <option value={1}>1 Standard</option>
                  </select>
                  <input
                    type="number"
                    min={0}
                    value={reqVersion}
                    onChange={(e) => setReqVersion(e.target.value)}
                    aria-label="Expected version"
                    className="px-3 py-2 border border-slate-300 rounded text-sm min-h-[44px]"
                  />
                </div>
                <p className="text-xs text-slate-600">
                  Lowering requested below committed releases CLAIMED deliveries automatically, or prompts Redirect for PICKED_UP goods.
                </p>
                {previewBelowDelivered && (
                  <div role="status" className="text-xs bg-[#FEE4E2] text-[#B42318] p-2.5 rounded">
                    Release preview: {parsedReqQty} is below already delivered units ({currentReq?.delivered}). Edit will be rejected.
                  </div>
                )}
                {previewBlockedByPickedUp && (
                  <div role="status" className="text-xs bg-[#FEF3C7] text-[#B45309] p-2.5 rounded">
                    Release preview: {matchingPickedUp.length} in-transit (PICKED_UP) delivery must be redirected below before cutting to {parsedReqQty}.
                  </div>
                )}
                {!previewBlockedByPickedUp && previewReleases.length > 0 && (
                  <div role="status" className="text-xs bg-[#FEF3C7] text-[#B45309] p-2.5 rounded">
                    Release preview: saving will atomically release {previewReleases.length} CLAIMED{' '}
                    {previewReleases.length === 1 ? 'delivery' : 'deliveries'} (
                    {previewReleases.map((d) => `${d.id}: ${d.qty} ${d.item}`).join(', ')}) back to available stock.
                  </div>
                )}
                <button
                  type="submit"
                  disabled={upsertReqM.isPending}
                  className="px-4 py-2 rounded bg-[#245D9C] text-white text-sm font-medium min-h-[44px]"
                >
                  Save request
                </button>
              </form>
            </div>

            <section className="bg-white rounded-lg border border-slate-200 p-4 space-y-3">
              <h2 className="font-semibold">Redirect in-transit (PICKED_UP) deliveries</h2>
              {pickedUpDeliveries.length === 0 ? (
                <p className="text-sm text-slate-600">No deliveries currently in transit.</p>
              ) : (
                <div className="space-y-2">
                  {pickedUpDeliveries.map((d) => (
                    <div
                      key={d.id}
                      className="p-3 rounded border border-slate-200 flex flex-wrap items-center justify-between gap-2 text-sm"
                    >
                      <span>
                        {d.id}: {d.qty} {d.item} ({d.centerId} → {d.shelterId})
                      </span>
                      <div className="flex items-center gap-2">
                        <select
                          value={redirectTo[d.id] ?? ''}
                          onChange={(e) =>
                            setRedirectTo((prev) => ({ ...prev, [d.id]: e.target.value }))
                          }
                          className="px-2 py-1.5 border border-slate-300 rounded text-sm min-h-[44px]"
                        >
                          <option value="">Select target shelter</option>
                          {(sheltersQ.data ?? [])
                            .filter((s) => s.id !== d.shelterId)
                            .map((s) => (
                              <option key={s.id} value={s.id}>
                                {s.id} — {s.name}
                              </option>
                            ))}
                        </select>
                        <button
                          type="button"
                          disabled={!redirectTo[d.id] || redirectM.isPending}
                          onClick={() =>
                            redirectM.mutate({ id: d.id, toShelterId: redirectTo[d.id] })
                          }
                          className="px-3 py-1.5 rounded bg-[#245D9C] text-white text-sm min-h-[44px] disabled:opacity-50"
                        >
                          Redirect
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>
        )}
      </div>
    </Layout>
  );
}
