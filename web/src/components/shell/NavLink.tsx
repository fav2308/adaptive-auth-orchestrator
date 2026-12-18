"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

/** Whether `href` is the screen being shown: `/` only on itself, others on their subpaths too. */
export function isCurrent(pathname: string, href: string): boolean {
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(`${href}/`);
}

/** A sidebar link that marks itself as the current page (the sidebar outlives navigation). */
export function NavLink({ href, children }: { href: string; children: ReactNode }) {
  const pathname = usePathname() ?? "";
  return (
    <Link
      href={href}
      className="nav__link"
      aria-current={isCurrent(pathname, href) ? "page" : undefined}
    >
      {children}
    </Link>
  );
}
