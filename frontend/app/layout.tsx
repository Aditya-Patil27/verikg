import type { Metadata, Viewport } from "next";
import { Archivo, IBM_Plex_Mono } from "next/font/google";

import { Shell } from "@/components/Shell";

import "./globals.css";

const display = Archivo({ subsets: ["latin"], weight: ["400", "500", "600", "700"], variable: "--font-display" });
const mono = IBM_Plex_Mono({ subsets: ["latin"], weight: ["400", "500", "600"], variable: "--font-mono" });

export const metadata: Metadata = {
  title: { default: "VeriKG", template: "%s · VeriKG" },
  description: "Verified knowledge-graph extraction: every triple, every verdict, every retry, explained.",
};

export const viewport: Viewport = { themeColor: "#080c10", width: "device-width", initialScale: 1 };

// Set the theme before first paint so a light-theme reader never sees a dark flash.
const themeScript = `try{var t=localStorage.getItem("verikg-theme");if(t==="light"||t==="dark")document.documentElement.dataset.theme=t;}catch(e){}`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" data-theme="dark" className={`${display.variable} ${mono.variable}`} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeScript }} />
      </head>
      <body>
        <Shell>{children}</Shell>
      </body>
    </html>
  );
}
