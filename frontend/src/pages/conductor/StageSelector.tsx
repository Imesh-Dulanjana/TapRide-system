import { useState } from 'react';
import { ChevronLeft, ChevronRight, MapPin } from 'lucide-react';
import { errorText } from '../../lib/api';
import type { RouteInfo } from '../../lib/types';
import { Alert, Button, Select } from '../../components/ui';
import { activeStages, setCurrentStage } from './useConductor';

/** The conductor marks the stage the bus is at; it is encoded in the dynamic Entry/Exit QR. */
export default function StageSelector({ route, currentStageId, onChanged }: {
  route: RouteInfo; currentStageId: number | null; onChanged: (stageId: number) => void;
}) {
  const stages = activeStages(route);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const index = stages.findIndex((s) => s.id === currentStageId);

  const change = async (id: number) => {
    setBusy(true);
    setError(null);
    try {
      const r = await setCurrentStage(id);
      onChanged(r.current_stage_id);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <p className="mb-1.5 flex items-center gap-1 text-xs font-bold text-[#3c4860]"><MapPin className="h-3.5 w-3.5" /> Current stage</p>
      <div className="flex items-center gap-2">
        <Button variant="secondary" aria-label="Previous stage" title="Move the bus back to the previous stage" disabled={busy || index <= 0} onClick={() => change(stages[index - 1].id)}>
          <ChevronLeft className="h-4 w-4" />
        </Button>
        <Select value={currentStageId ?? ''} disabled={busy} onChange={(e) => e.target.value && change(Number(e.target.value))} aria-label="Current stage">
          <option value="">Select stage…</option>
          {stages.map((s) => <option key={s.id} value={s.id}>{s.stage_order}. {s.name}</option>)}
        </Select>
        <Button variant="secondary" aria-label="Next stage" title="Move the bus to the next stage" disabled={busy || index < 0 || index >= stages.length - 1} onClick={() => change(stages[index + 1].id)}>
          <ChevronRight className="h-4 w-4" />
        </Button>
      </div>
      {error && <Alert tone="error" className="mt-2">{error}</Alert>}
    </div>
  );
}
