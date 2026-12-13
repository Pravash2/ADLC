import React from "react";

export type BadgeVariant =
  | "accent"
  | "gate"
  | "success"
  | "danger"
  | "neutral"
  | "outline";

interface BadgeProps {
  children: React.ReactNode;
  variant?: BadgeVariant;
  className?: string;
}

export function Badge({ children, variant = "neutral", className = "" }: BadgeProps) {
  let variantStyles = "bg-[#EFEFEC] text-[#4B4B53]";

  if (variant === "accent") {
    variantStyles = "bg-[#EEF2FF] text-[#2440B8]";
  } else if (variant === "gate") {
    variantStyles = "bg-[#FFF1E6] text-[#9A3D0A]";
  } else if (variant === "success") {
    variantStyles = "bg-[#E9F6EE] text-[#14663E]";
  } else if (variant === "danger") {
    variantStyles = "bg-[#FDECEA] text-[#A11D12]";
  } else if (variant === "outline") {
    variantStyles = "bg-transparent border border-[#E4E4DF] text-[#5E5E66]";
  }

  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-xs font-medium tracking-tight whitespace-nowrap ${variantStyles} ${className}`}
    >
      {children}
    </span>
  );
}

