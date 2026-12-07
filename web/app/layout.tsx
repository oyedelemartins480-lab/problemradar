import type { Metadata, Viewport } from "next";
import { TabBar, TopBar } from "@/components/Nav";
import { getSnapshot } from "@/lib/data";
import { timeAgo } from "@/lib/format";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "ProblemRadar", template: "%s · ProblemRadar" },
  description: "Real, buildable problems found across YC, AI labs, big-tech engineering blogs, African tech press, regulators and user complaints.",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f7f8fa" },
    { media: "(prefers-color-scheme: dark)", color: "#0b0d12" },
  ],
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  const snap = getSnapshot();
  return (
    <html lang="en">
      <body>
        <TopBar demo={snap.demo} />
        <main className="main">
          <div className="container">{children}</div>
        </main>
        <footer className="footer">
          <div className="container">
            Updated {timeAgo(snap.generated_at)} · {snap.stats.items} items from {snap.stats.sources_total} sources · Built by Martins Oyedele
          </div>
        </footer>
        <TabBar />
      </body>
    </html>
  );
}
