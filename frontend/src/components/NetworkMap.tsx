import { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import type { Center, Delivery, PlanRow, Shelter } from '../types/api';

export function NetworkMap({
  centers,
  shelters,
  proposals,
  deliveries,
}: {
  centers: Center[];
  shelters: Shelter[];
  proposals: PlanRow[];
  deliveries: Delivery[];
}) {
  const mapRef = useRef<HTMLDivElement | null>(null);
  const leafletRef = useRef<L.Map | null>(null);
  const [listMode, setListMode] = useState(false);
  const [tileError, setTileError] = useState(false);

  useEffect(() => {
    if (listMode || !mapRef.current) return;

    const map = L.map(mapRef.current, {
      center: [23.23, 72.64],
      zoom: 12,
    });
    leafletRef.current = map;

    const tiles = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 18,
    });
    tiles.on('tileerror', () => setTileError(true));
    tiles.addTo(map);

    const bounds: [number, number][] = [];
    const centerById = new Map(centers.map((c) => [c.id, c]));
    const shelterById = new Map(shelters.map((s) => [s.id, s]));

    centers.forEach((c) => {
      bounds.push([c.lat, c.lon]);
      const icon = L.divIcon({
        className: 'wb-marker',
        html: '<div style="width:14px;height:14px;background:#245D9C;border:2px solid #fff;"></div>',
        iconSize: [14, 14],
      });
      L.marker([c.lat, c.lon], { icon })
        .bindPopup(`<strong>Pickup: ${c.name}</strong>`)
        .addTo(map);
    });

    shelters.forEach((s) => {
      bounds.push([s.lat, s.lon]);
      const hasUrgent = s.requests.some((r) => r.priority === 3 && r.outstanding > 0);
      const fulfilled = s.requests.length > 0 && s.requests.every((r) => r.outstanding === 0);
      const html = hasUrgent
        ? '<div style="width:0;height:0;border-left:8px solid transparent;border-right:8px solid transparent;border-bottom:14px solid #B45309;"></div>'
        : fulfilled
          ? '<div style="width:14px;height:14px;border-radius:9999px;background:#18794E;border:2px solid #fff;"></div>'
          : '<div style="width:14px;height:14px;border-radius:9999px;background:#2563EB;border:2px solid #fff;"></div>';
      const icon = L.divIcon({ className: 'wb-marker', html, iconSize: [16, 16] });
      L.marker([s.lat, s.lon], { icon })
        .bindPopup(`<strong>Shelter: ${s.name}</strong>`)
        .addTo(map);
    });

    proposals.forEach((row) => {
      const c = centerById.get(row.centerId);
      const s = shelterById.get(row.shelterId);
      if (c && s) {
        L.polyline(
          [
            [c.lat, c.lon],
            [s.lat, s.lon],
          ],
          { color: '#245D9C', weight: 2, dashArray: '6 6' },
        )
          .bindTooltip(`${row.qty} ${row.item} (${row.distanceKm} km straight-line)`)
          .addTo(map);
      }
    });

    deliveries
      .filter((d) => d.status === 'CLAIMED' || d.status === 'PICKED_UP')
      .forEach((d) => {
        const c = centerById.get(d.centerId);
        const s = shelterById.get(d.shelterId);
        if (c && s) {
          L.polyline(
            [
              [c.lat, c.lon],
              [s.lat, s.lon],
            ],
            { color: '#18794E', weight: 3 },
          )
            .bindTooltip(`Active ${d.status}: ${d.qty} ${d.item}`)
            .addTo(map);
        }
      });

    if (bounds.length > 0) {
      map.fitBounds(bounds, { padding: [24, 24] });
    }

    return () => {
      map.remove();
      leafletRef.current = null;
    };
  }, [centers, shelters, proposals, deliveries, listMode]);

  return (
    <section className="bg-white rounded-lg border border-slate-200 p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold text-[#182B3A]">Relief network map</h2>
          <p className="text-xs text-slate-600">
            Blue square = pickup · Amber triangle = urgent shelter · Green circle = fulfilled ·
            Dashed = proposal (straight-line) · Solid = active delivery
          </p>
        </div>
        <button
          type="button"
          onClick={() => setListMode((v) => !v)}
          className="px-3 py-1.5 rounded border border-slate-300 text-xs font-medium min-h-[44px]"
        >
          {listMode || tileError ? 'Show map view' : 'Accessible list view'}
        </button>
      </div>

      {tileError && !listMode && (
        <div role="status" className="text-xs text-[#B45309] bg-[#FEF3C7] px-3 py-2 rounded">
          Map tiles unavailable — showing accessible network list below.
        </div>
      )}

      {!listMode && !tileError ? (
        <div ref={mapRef} className="h-72 w-full rounded border border-slate-200 z-0" />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-sm">
          <div>
            <h3 className="font-semibold mb-1">Collection centres</h3>
            <ul className="space-y-1">
              {centers.map((c) => (
                <li key={c.id} className="p-2 bg-slate-50 rounded border border-slate-200">
                  {c.id.toUpperCase()} {c.name} ({c.lat.toFixed(4)}, {c.lon.toFixed(4)})
                </li>
              ))}
            </ul>
          </div>
          <div>
            <h3 className="font-semibold mb-1">Shelters</h3>
            <ul className="space-y-1">
              {shelters.map((s) => (
                <li key={s.id} className="p-2 bg-slate-50 rounded border border-slate-200">
                  {s.id.toUpperCase()} {s.name} ({s.lat.toFixed(4)}, {s.lon.toFixed(4)})
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </section>
  );
}
