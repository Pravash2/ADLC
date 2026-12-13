import React, { useState } from "react";
import { Button } from "@/components/common/Button";
import { WorkItem, Stage, StageSchema } from "@/lib/api/schemas";
import { useStartRun } from "@/lib/api/hooks";

interface StartRunModalProps {
  isOpen: boolean;
  onClose: () => void;
  workItems: WorkItem[];
}

export function StartRunModal({ isOpen, onClose, workItems }: StartRunModalProps) {
  const [selectedItemId, setSelectedItemId] = useState<string>(workItems[0]?.id || "");
  const [selectedStage, setSelectedStage] = useState<Stage>("plan");
  const [error, setError] = useState<string | null>(null);

  const startRunMutation = useStartRun();

  if (!isOpen) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedItemId) {
      setError("Please select a work item");
      return;
    }

    try {
      setError(null);
      await startRunMutation.mutateAsync({
        id: selectedItemId,
        payload: { stage: selectedStage },
      });
      onClose();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to start run";
      setError(msg);
    }
  };

  const stages: Stage[] = ["plan", "design", "build", "test", "release"];

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="start-run-title"
    >
      <div className="bg-surface border border-border rounded-card p-6 w-full max-w-md shadow-lg flex flex-col gap-4">
        <div className="flex items-center justify-between pb-2 border-b border-border">
          <h2 id="start-run-title" className="font-heading font-semibold text-base text-body">
            Start Agent Run
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="text-muted hover:text-body text-xs min-h-[30px] px-2"
            aria-label="Close dialog"
          >
            ✕
          </button>
        </div>

        {error && (
          <div className="bg-danger-soft text-danger-text border border-[#FDECEA] p-2.5 rounded-control text-xs">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="flex flex-col gap-4">
          <div className="flex flex-col gap-1.5">
            <label htmlFor="select-work-item" className="text-xs font-semibold text-body">
              Work item
            </label>
            <select
              id="select-work-item"
              value={selectedItemId}
              onChange={(e) => setSelectedItemId(e.target.value)}
              className="min-h-[44px] px-3 border border-border rounded-control bg-surface text-body text-xs focus-visible:outline-2 focus-visible:outline-accent"
            >
              {workItems.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.external_key} - {item.title.slice(0, 45)}...
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-col gap-1.5">
            <label htmlFor="select-stage" className="text-xs font-semibold text-body">
              Target stage
            </label>
            <select
              id="select-stage"
              value={selectedStage}
              onChange={(e) => setSelectedStage(e.target.value as Stage)}
              className="min-h-[44px] px-3 border border-border rounded-control bg-surface text-body text-xs capitalize focus-visible:outline-2 focus-visible:outline-accent"
            >
              {stages.map((stg) => (
                <option key={stg} value={stg}>
                  {stg}
                </option>
              ))}
            </select>
          </div>

          <div className="flex justify-end gap-2 pt-2 border-t border-border mt-2">
            <Button variant="secondary" onClick={onClose} size="sm">
              Cancel
            </Button>
            <Button
              type="submit"
              variant="primary"
              size="sm"
              disabled={startRunMutation.isPending}
            >
              {startRunMutation.isPending ? "Starting..." : "Start Run"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
