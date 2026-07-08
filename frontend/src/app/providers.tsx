import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { PropsWithChildren } from "react";
import { EvidenceDrawerProvider } from "@/widgets/EvidenceDrawer";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 10_000,
      refetchOnWindowFocus: false,
    },
  },
});

export function AppProviders({ children }: PropsWithChildren) {
  return (
    <QueryClientProvider client={queryClient}>
      <EvidenceDrawerProvider>{children}</EvidenceDrawerProvider>
    </QueryClientProvider>
  );
}
