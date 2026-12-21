import { signOut } from "@/app/login/actions";

/** A form, so it works before the page's scripts have loaded. */
export function SignOutButton() {
  return (
    <form action={signOut}>
      <button
        type="submit"
        className="flex min-h-12 w-full items-center justify-center rounded-lg text-xs text-muted transition-colors duration-150 hover:text-text md:min-h-11 md:justify-start md:px-3 md:text-sm"
      >
        Sign out
      </button>
    </form>
  );
}
