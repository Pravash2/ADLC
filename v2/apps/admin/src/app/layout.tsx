import type { Metadata } from "next";
import "./globals.css";
import { AppProviders } from "@/components/providers/AppProviders";
import { Sidebar } from "@/components/layout/Sidebar";
import { Tour } from "@/components/common/Tour";

export const metadata: Metadata = {
  title: "ADLC Admin Panel · PocketCounsel",
  description: "Agentic Development Life Cycle Admin & Approval Gates",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen flex flex-col md:flex-row bg-background text-body font-sans antialiased">
        <AppProviders>
          <Sidebar />
          <main className="flex-1 min-w-0 p-5 md:p-8 flex flex-col gap-6 overflow-y-auto">
            {children}
          </main>
          <Tour />
        </AppProviders>
      </body>
    </html>
  );
}

