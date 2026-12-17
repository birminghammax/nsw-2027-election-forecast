import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "2027 NSW State Election Forecast",
  description:
    "Deterministic seat projection and verified polling tracker for the 13 March 2027 New South Wales Legislative Assembly election (93 seats).",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en-AU">
      <body className="min-h-screen flex flex-col">
        <header className="border-b border-stone-200 bg-white">
          <div className="mx-auto max-w-6xl px-4 sm:px-6 py-4 flex flex-wrap items-baseline justify-between gap-2">
            <div>
              <h1 className="text-lg font-semibold tracking-tight text-stone-950">
                NSW 2027 State Election Forecast
              </h1>
              <p className="text-xs text-stone-600">
                Legislative Assembly · 93 seats · Majority threshold: 47 · Election date: 13 Mar 2027
              </p>
            </div>
            <nav className="flex gap-4 text-xs font-medium text-stone-600">
              <a href="#seats" className="hover:text-stone-950">
                Seat Projection
              </a>
              <a href="#trend" className="hover:text-stone-950">
                2PP Trend
              </a>
              <a href="#electorates" className="hover:text-stone-950">
                93 Electorates
              </a>
              <a href="#audit" className="hover:text-stone-950">
                Data Sources &amp; Audit
              </a>
            </nav>
          </div>
        </header>
        <main className="mx-auto w-full max-w-6xl flex-1 px-4 sm:px-6 py-8">{children}</main>
        <footer className="border-t border-stone-200 bg-white py-5 text-xs text-stone-500">
          <div className="mx-auto max-w-6xl px-4 sm:px-6 flex flex-wrap justify-between gap-2">
            <span>Every displayed figure traces to a verified source file in data/verified/.</span>
            <span>Zero synthetic or placeholder data.</span>
          </div>
        </footer>
      </body>
    </html>
  );
}
