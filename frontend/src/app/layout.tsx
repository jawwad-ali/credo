import type { Metadata, Viewport } from "next";
import { Poppins } from "next/font/google";
import "./globals.css";

const poppins = Poppins({
  variable: "--font-poppins",
  subsets: ["latin"],
  weight: ["400", "500", "600"],
});

export const metadata: Metadata = {
  title: { default: "Credo operator", template: "%s | Credo" },
  description: "Payments, ledger and fees of the Credo platform.",
  // An operator tool: search engines have no business listing it.
  robots: { index: false, follow: false },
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
      <body className="min-h-dvh">{children}</body>
    </html>
  );
}
