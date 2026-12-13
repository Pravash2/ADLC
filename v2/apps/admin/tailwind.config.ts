import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        background: "#F6F6F3",
        surface: "#FFFFFF",
        border: "#E4E4DF",
        body: "#17171A",
        muted: "#5E5E66",
        accent: {
          DEFAULT: "#2F54EB",
          text: "#2440B8",
          soft: "#EEF2FF",
        },
        gate: {
          DEFAULT: "#C2410C",
          text: "#9A3D0A",
          soft: "#FFF1E6",
        },
        success: {
          DEFAULT: "#16794A",
          text: "#14663E",
          soft: "#E9F6EE",
        },
        danger: {
          DEFAULT: "#B42318",
          text: "#A11D12",
          soft: "#FDECEA",
        },
        neutralchip: {
          text: "#4B4B53",
          bg: "#EFEFEC",
        },
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "BlinkMacSystemFont", "Segoe UI", "sans-serif"],
        heading: ["'Space Grotesk'", "Inter", "sans-serif"],
      },
      borderRadius: {
        control: "8px",
        card: "12px",
      },
      boxShadow: {
        hairline: "0 0 0 1px #E4E4DF",
      },
    },
  },
  plugins: [],
};
export default config;

