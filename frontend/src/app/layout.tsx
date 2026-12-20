import type { Metadata, Viewport } from "next";
import { Poppins } from "next/font/google";
import { Nav } from "@/components/nav";
import "./globals.css";

const poppins = Poppins({
  variable: "--font-poppins",
  subsets: ["latin"],
  weight: ["400", "500", "600"],
});

export const metadata: Metadata = {
  title: { default: "Credo operator", template: "%s | Credo" },
  description: "Payments, ledger and fees of the Credo platform.",
};

// The browser's own bars match the page background (DESIGN.md).
export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#fbf8fb" },
    { media: "(prefers-color-scheme: dark)", color: "#150e16" },
  ],
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${poppins.variable} antialiased`}>
      <body className="min-h-dvh md:flex">
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:absolute focus:z-20 focus:bg-surface focus:p-3"
        >
          Skip to content
        </a>
        <Nav />
        {/* The bottom padding keeps the last row clear of the phone's navigation bar. */}
        <main id="main" className="min-w-0 flex-1 px-4 pt-6 pb-24 md:px-10 md:py-10">
          {children}
        </main>
      </body>
    </html>
  );
}
