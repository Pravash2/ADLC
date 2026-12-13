import React from "react";

export function PipelineFlowBanner() {
  const steps = [
    { num: 1, title: "Ready", role: "Labelled in Jira", type: "agent", time: "Agent" },
    { num: 2, title: "Analyse", role: "Finds the root cause", type: "agent", time: "Agent" },
    { num: 3, title: "Review analysis", role: "You approve", type: "gate", time: "You" },
    { num: 4, title: "Fix", role: "Writes it in a sandbox", type: "agent", time: "Agent" },
    { num: 5, title: "Check", role: "Tests and lint", type: "agent", time: "Agent" },
    { num: 6, title: "Review fix", role: "You merge", type: "gate", time: "You" },
    { num: 7, title: "Done", role: "Jira moves to Done", type: "success", time: "Done" },
  ];

  return (
    <div className="bg-surface border border-border rounded-card p-3.5 flex flex-col gap-2">
      <div className="flex items-center justify-between text-xs text-muted px-1">
        <span className="font-medium text-body">End-to-end flow</span>
        <div className="flex items-center gap-3 text-[11px]">
          <span className="flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-accent" />
            Agent stages
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-gate" />
            Human gates
          </span>
        </div>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-7 gap-2">
        {steps.map((s) => {
          const isGate = s.type === "gate";
          const isSuccess = s.type === "success";

          let borderStyles = "border-[#E4E4DF] bg-[#FAFAF8]";
          let numColor = "text-muted";
          let badgeText = "text-muted";

          if (isGate) {
            borderStyles = "border-[#FBD1B7] bg-gate-soft text-gate-text";
            numColor = "text-gate";
            badgeText = "text-gate-text font-semibold";
          } else if (isSuccess) {
            borderStyles = "border-[#BBE5CD] bg-success-soft text-success-text";
            numColor = "text-success";
            badgeText = "text-success-text font-semibold";
          } else {
            borderStyles = "border-[#D7E2FE] bg-accent-soft text-accent-text";
            numColor = "text-accent";
            badgeText = "text-accent-text font-semibold";
          }

          return (
            <div
              key={s.num}
              className={`border rounded-control p-2 flex flex-col gap-0.5 text-xs ${borderStyles}`}
            >
              <div className="flex items-center justify-between">
                <span className={`text-[10px] font-bold ${numColor}`}>{s.num}.</span>
                <span className="text-[10px] text-muted">{s.time}</span>
              </div>
              <span className={`font-semibold text-xs leading-tight ${badgeText}`}>{s.title}</span>
              <span className="text-[11px] text-muted leading-tight">{s.role}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
