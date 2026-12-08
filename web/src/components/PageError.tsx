// A page that fails to draw says so where it would have been, with the header and the other pages still working:
// without it, one render error blanks the whole app. A new address (a tab or a search changes only the query) starts
// afresh, and Try again reads the page's answers anew: the answers are cached for the build, so drawing the same
// one again would only fail again.
import { useQueryClient } from "@tanstack/react-query";
import { Component, type ReactNode } from "react";
import { useLocation } from "react-router";
import { Failed } from "./Failed.tsx";

class Boundary extends Component<
  { children: ReactNode; resetKey: string; refetch: () => Promise<unknown> },
  { error: unknown; key: string }
> {
  state: { error: unknown; key: string } = { error: null, key: this.props.resetKey };

  static getDerivedStateFromError(error: unknown) {
    return { error };
  }

  // a new address clears a failure, without remounting the page (its filters write the address as the reader types)
  static getDerivedStateFromProps(props: { resetKey: string }, state: { key: string }) {
    return props.resetKey === state.key ? null : { error: null, key: props.resetKey };
  }

  componentDidCatch(error: unknown) {
    console.error("page failed to draw", error);
  }

  render() {
    if (this.state.error == null) return this.props.children;
    return (
      <>
        <h1>This page could not be shown</h1>
        <Failed
          what="this page"
          error={this.state.error}
          why="Something in its answer could not be shown; the other pages still work."
          detailLabel="What went wrong"
          retry={() => void this.props.refetch().finally(() => this.setState({ error: null }))}
        />
      </>
    );
  }
}

export function PageError({ children }: { children: ReactNode }) {
  const { pathname, search } = useLocation();
  const qc = useQueryClient();
  return (
    <Boundary
      resetKey={pathname + search}
      // the answers read anew, so Try again does not draw the cached one that failed: the failed page is unmounted,
      // so its answers are not "active"; every tool answer is reset, and each is read again only when a page uses it
      refetch={() => qc.resetQueries({ queryKey: ["tool"] })}
    >
      {children}
    </Boundary>
  );
}
