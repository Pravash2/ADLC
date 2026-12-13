/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,

  // In hybrid mode, only the board, detail, and approvals endpoints go to the live server.
  // Setup wizard, metrics, agents, and audit log remain handled locally.
  async rewrites() {
    const mode = process.env.NEXT_PUBLIC_API_MODE;
    if (mode !== "hybrid" && mode !== "live") return [];
    const origin = process.env.ADLC_API_ORIGIN || "http://127.0.0.1:8765";

    if (mode === "hybrid") {
      return [
        { source: "/api/v1/work-items", destination: `${origin}/api/v1/work-items` },
        { source: "/api/v1/work-items/:path*", destination: `${origin}/api/v1/work-items/:path*` },
        { source: "/api/v1/approvals", destination: `${origin}/api/v1/approvals` },
        { source: "/api/v1/approvals/:path*", destination: `${origin}/api/v1/approvals/:path*` },
      ];
    }

    return [{ source: "/api/v1/:path*", destination: `${origin}/api/v1/:path*` }];
  },
};

export default nextConfig;
