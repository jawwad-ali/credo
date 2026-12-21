import { Nav } from "@/components/nav";

/** The signed-in screens: navigation and content. The sign-in page lives outside this group. */
export default function DashboardLayout({ children }: LayoutProps<"/">) {
  return (
    <div className="min-h-dvh md:flex">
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
    </div>
  );
}
