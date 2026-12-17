import type { Metadata } from "next";
import { JetBrains_Mono, Schibsted_Grotesk } from "next/font/google";
import "./globals.css";

const ui = Schibsted_Grotesk({ variable: "--font-ui", subsets: ["latin"] });
const ref = JetBrains_Mono({ variable: "--font-ref", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Tarnwick Talent | Agency AI platform demo",
  description: "Demo on a fictional recruitment agency with generated data.",
  robots: { index: false },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${ui.variable} ${ref.variable}`}>
      <body className="min-h-dvh">{children}</body>
    </html>
  );
}
