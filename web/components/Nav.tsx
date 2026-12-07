"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { IconBoard, IconEvals, IconGraph, IconSources, RadarMark } from "./icons";

const LINKS = [
  { href: "/", label: "Problems", Icon: IconBoard },
  { href: "/graph/", label: "Graph", Icon: IconGraph },
  { href: "/sources/", label: "Sources", Icon: IconSources },
  { href: "/evals/", label: "Evals", Icon: IconEvals },
];

function isActive(path: string, href: string) {
  return href === "/" ? path === "/" || path.startsWith("/problem") : path.startsWith(href);
}

export function TopBar({ demo }: { demo: boolean }) {
  const path = usePathname() || "/";
  return (
    <header className="topbar">
      <div className="container topbar-inner">
        <Link href="/" className="brand" aria-label="ProblemRadar home">
          <RadarMark className="brand-mark" />
          ProblemRadar
        </Link>
        {demo && <span className="demo-pill" title="Fictional demo data. Run the pipeline for real data.">Demo data</span>}
        <nav className="topnav" aria-label="Main">
          {LINKS.map(({ href, label }) => (
            <Link key={href} href={href} aria-current={isActive(path, href) ? "page" : undefined}>
              {label}
            </Link>
          ))}
        </nav>
      </div>
    </header>
  );
}

export function TabBar() {
  const path = usePathname() || "/";
  return (
    <nav className="tabbar" aria-label="Main">
      {LINKS.map(({ href, label, Icon }) => (
        <Link key={href} href={href} aria-current={isActive(path, href) ? "page" : undefined}>
          <Icon />
          {label}
        </Link>
      ))}
    </nav>
  );
}
