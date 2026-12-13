import React from "react";

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "danger" | "warning" | "success" | "ghost";
  size?: "sm" | "md" | "lg";
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ children, variant = "secondary", size = "md", className = "", ...props }, ref) => {
    let variantStyles = "bg-[#FFFFFF] border border-[#E4E4DF] text-[#17171A] hover:bg-[#F6F6F3]";
    if (variant === "primary") {
      variantStyles = "bg-[#2F54EB] text-[#FFFFFF] hover:bg-[#2440B8] border-transparent font-semibold";
    } else if (variant === "danger") {
      variantStyles = "bg-[#B42318] text-[#FFFFFF] hover:bg-[#A11D12] border-transparent font-semibold";
    } else if (variant === "warning") {
      variantStyles = "bg-[#C2410C] text-[#FFFFFF] hover:bg-[#9A3D0A] border-transparent font-semibold";
    } else if (variant === "success") {
      variantStyles = "bg-[#16794A] text-[#FFFFFF] hover:bg-[#14663E] border-transparent font-semibold";
    } else if (variant === "ghost") {
      variantStyles = "bg-transparent text-[#5E5E66] hover:bg-[#EFEFEC] border-transparent";
    }

    // Ensure 44px min target size for accessible touch targets
    const sizeStyles =
      size === "sm"
        ? "min-h-[44px] px-3 text-xs"
        : size === "lg"
        ? "min-h-[44px] px-5 text-base"
        : "min-h-[44px] px-4 text-sm";

    return (
      <button
        ref={ref}
        type={props.type || "button"}
        className={`inline-flex items-center justify-center gap-2 rounded-control font-medium transition-colors focus-visible:outline-2 focus-visible:outline-[#2F54EB] disabled:opacity-50 disabled:cursor-not-allowed ${sizeStyles} ${variantStyles} ${className}`}
        {...props}
      >
        {children}
      </button>
    );
  }
);
Button.displayName = "Button";

