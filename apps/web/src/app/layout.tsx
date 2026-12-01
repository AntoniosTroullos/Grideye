import type { Metadata } from "next";
import { GeistSans } from "geist/font/sans";
import { GeistMono } from "geist/font/mono";
import "maplibre-gl/dist/maplibre-gl.css";
import "./globals.css";
import { Providers } from "@/components/providers";

export const metadata: Metadata = {
  title: "GRIDEYE · Market & Organizational Intelligence",
  description: "AI-native market and organizational intelligence for grid operators (hackathon build, synthetic demo tenant).",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${GeistSans.variable} ${GeistMono.variable} dark`}>
      <body className="min-h-screen font-sans text-[13px]">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
