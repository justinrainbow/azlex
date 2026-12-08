// A link to a page outside the app, built from an address in the data: opened in a new tab, and only where the
// address is a web one (http or https). Any other ("javascript:", a bare path) is shown as the plain text it links,
// never as a link with nowhere to go.
import type { ReactNode } from "react";
import { webHref } from "../format.ts";

export function WebLink({
  href,
  className,
  children,
}: {
  href: string | null | undefined;
  className?: string;
  children: ReactNode;
}) {
  const url = webHref(href);
  return url ? (
    <a href={url} target="_blank" rel="noreferrer" className={className}>
      {children}
    </a>
  ) : (
    <span className={className}>{children}</span>
  );
}
