import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '../api/client';
import { EventTimeline } from '../components/EventTimeline';
import { Layout } from '../components/Layout';

export function EventsPage() {
  const [eventType, setEventType] = useState('');
  const [cursor, setCursor] = useState<string | undefined>(undefined);

  const eventsQ = useQuery({
    queryKey: ['events', eventType, cursor],
    queryFn: () => api.events(30, cursor, eventType || undefined),
    refetchInterval: 15000,
  });

  return (
    <Layout title="Audit event log">
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <select
            aria-label="Filter by event type"
            value={eventType}
            onChange={(e) => {
              setEventType(e.target.value);
              setCursor(undefined);
            }}
            className="px-3 py-2 border border-slate-300 rounded bg-white text-sm min-h-[44px]"
          >
            <option value="">All event types</option>
            {[
              'CenterCreated',
              'StockAdded',
              'ShelterCreated',
              'DemandUpdated',
              'StockReserved',
              'DeliveryPickedUp',
              'DeliveryCompleted',
              'DeliveryCancelled',
              'DeliveriesReleased',
              'DeliveryRedirected',
            ].map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>

          <div className="flex gap-2">
            {cursor && (
              <button
                type="button"
                onClick={() => setCursor(undefined)}
                className="px-3 py-2 rounded border border-slate-300 bg-white text-sm min-h-[44px]"
              >
                Newest
              </button>
            )}
            {eventsQ.data?.nextCursor && (
              <button
                type="button"
                onClick={() => setCursor(eventsQ.data?.nextCursor ?? undefined)}
                className="px-3 py-2 rounded border border-slate-300 bg-white text-sm min-h-[44px]"
              >
                Older events
              </button>
            )}
          </div>
        </div>

        <EventTimeline events={eventsQ.data?.items ?? []} />
      </div>
    </Layout>
  );
}
