"use client";
import { Shell } from "@/components/shell";
import { AppProvider } from "@/lib/app";

export default function DeskLayout({ children }: { children: React.ReactNode }) {
  return <AppProvider><Shell>{children}</Shell></AppProvider>;
}
