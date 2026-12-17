import type { LedgerEntry } from '../types/api';

export function LedgerBars({ ledger }: { ledger: LedgerEntry[] }) {
  if (ledger.length === 0) {
    return (
      <div className="bg-white rounded-lg border border-slate-200 p-4 text-sm text-slate-600">
        No stock recorded yet. Add stock in Network to view the conservation ledger.
      </div>
    );
  }

  return (
    <section
      aria-label="Conservation ledger per centre"
      className="bg-white rounded-lg border border-slate-200 p-4 space-y-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-base font-semibold text-[#182B3A]">Conservation ledger</h2>
        <span className="text-xs text-slate-600">
          received = available + reserved + inTransit + delivered
        </span>
      </div>

      <div className="space-y-3">
        {ledger.map((row) => {
          const total = Math.max(1, row.received);
          const pct = (n: number) => `${(n / total) * 100}%`;
          const balanced =
            row.received === row.available + row.reserved + row.inTransit + row.delivered;

          return (
            <div key={`${row.centerId}-${row.item}`} className="space-y-1">
              <div className="flex flex-wrap justify-between text-sm gap-2">
                <span className="font-medium">
                  {row.centerId.toUpperCase()} {row.centerName} · {row.item}
                </span>
                <span className="font-mono text-xs text-slate-700">
                  {row.received} = {row.available} + {row.reserved} + {row.inTransit} +{' '}
                  {row.delivered}{' '}
                  <span
                    className={
                      balanced ? 'text-[#18794E] font-semibold' : 'text-[#B42318] font-semibold'
                    }
                  >
                    {balanced ? 'Balanced' : 'Mismatch'}
                  </span>
                </span>
              </div>
              <div
                className="h-3 w-full rounded bg-slate-100 overflow-hidden flex"
                role="img"
                aria-label={`${row.centerName} ${row.item}: ${row.available} available, ${row.reserved} reserved, ${row.inTransit} in transit, ${row.delivered} delivered`}
              >
                <div style={{ width: pct(row.available) }} className="bg-[#245D9C]" title="Available" />
                <div style={{ width: pct(row.reserved) }} className="bg-[#B45309]" title="Reserved" />
                <div style={{ width: pct(row.inTransit) }} className="bg-[#2563EB]" title="In transit" />
                <div style={{ width: pct(row.delivered) }} className="bg-[#18794E]" title="Delivered" />
              </div>
              <div className="flex flex-wrap gap-3 text-xs text-slate-600">
                <span>Available: {row.available}</span>
                <span>Reserved: {row.reserved}</span>
                <span>In transit: {row.inTransit}</span>
                <span>Delivered: {row.delivered}</span>
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
