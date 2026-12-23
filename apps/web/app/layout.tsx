import type { Metadata, Viewport } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";

// globals.css reads `--font-sans` and `--font-geist-mono`.
const geistSans = Geist({
  variable: "--font-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: {
    default: "GRIDEYE: grid risk intelligence",
    template: "%s · GRIDEYE",
  },
  description:
    "Risk intelligence for grid infrastructure projects from public news and open data: events, evidence and sources.",
};

// The app has one theme, and it is light (globals.css). The value is the grey of the top bar (--sidebar):
// change them together.
export const viewport: Viewport = {
  themeColor: "#EDF0F4",
  colorScheme: "light",
};

// The frame of the pages (the sidebar and the top bar) is in app/(app)/layout.tsx: the login page has none.
export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}>
      <body className="bg-background text-foreground">{children}</body>
    </html>
  );
}
