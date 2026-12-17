import type { AuditEvent } from '../types/api';

export function EventTimeline({ events }: { events: AuditEvent[] }) {
  if (events.length === 0) {
    return (
      <div className="bg-white rounded-lg border border-slate-200 p-4 text-sm text-slate-600">
        No audit events recorded yet.
      </div>
    );
  }

  return (
    <ul className="bg-white rounded-lg border border-slate-200 divide-y divide-slate-200">
      {events.map((ev) => (
        <li key={ev.eventId} className="p-3 text-sm flex flex-wrap justify-between gap-2">
          <div>
            <span className="font-semibold text-[#182B3A]">{ev.type}</span>{' '}
            <span className="text-slate-600">on {ev.entityId}</span>
            <div className="text-xs text-slate-500 mt-0.5 font-mono">
              {JSON.stringify(ev.data)}
            </div>
          </div>
          <span className="text-xs text-slate-500">{ev.createdAt}</span>
        </li>
      ))}
    </ul>
  );
}
