import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import { Suspense } from "react";
import { AuthGate } from "@/components/AuthGate";
import { BuilderShell } from "@/components/BuilderPanel";
import { Sidebar } from "@/components/Sidebar";
import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Agent Builder",
  description: "Build AI agents with knowledge bases, skills and tools",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body className={`${geistSans.variable} ${geistMono.variable} antialiased`}>
        <AuthGate>
          <div className="flex min-h-screen flex-col md:flex-row">
            <Suspense fallback={<aside className="w-full md:w-60" />}>
              <Sidebar />
            </Suspense>
            <BuilderShell>{children}</BuilderShell>
          </div>
        </AuthGate>
      </body>
    </html>
  );
}
