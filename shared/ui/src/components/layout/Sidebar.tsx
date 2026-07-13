"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard,
  Search,
  GitFork,
  Settings,
  Zap,
} from "lucide-react";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/dashboard", label: "Dashboard",    icon: LayoutDashboard },
  { href: "/rca",       label: "RCA Workspace", icon: Search },
  { href: "/graph",     label: "Graph Explorer", icon: GitFork },
  { href: "/settings",  label: "Settings",       icon: Settings },
];

export function Sidebar() {
  const pathname = usePathname();
  return (
    <aside className="flex h-full w-56 flex-col border-r border-gray-200 bg-white">
      {/* Logo */}
      <div className="flex items-center gap-2 px-4 py-5 border-b border-gray-100">
        <Zap className="h-5 w-5 text-blue-600" />
        <span className="font-semibold text-sm text-gray-900 leading-tight">
          Supply Chain<br />
          <span className="text-blue-600 font-bold">CausalGraph</span>
        </span>
      </div>

      {/* Navigation */}
      <nav className="flex-1 space-y-0.5 p-3">
        {NAV.map(({ href, label, icon: Icon }) => (
          <Link
            key={href}
            href={href}
            className={cn(
              "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
              pathname.startsWith(href)
                ? "bg-blue-50 text-blue-700"
                : "text-gray-600 hover:bg-gray-50 hover:text-gray-900",
            )}
          >
            <Icon className="h-4 w-4 shrink-0" />
            {label}
          </Link>
        ))}
      </nav>

      <div className="border-t border-gray-100 px-4 py-3">
        <p className="text-xs text-gray-400">v2.0.0 · Ontology 2.0</p>
      </div>
    </aside>
  );
}
