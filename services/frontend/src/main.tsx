import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import App from "./App";
import { isDataProviderBusy } from "./api/client";
import { ScreenerProvider } from "./contexts/ScreenerContext";
import "./index.css";

// When the data provider is busy, wait for its Retry-After (capped) before the
// single retry, so the retry does not hit the same rate limit again.
const MAX_BUSY_RETRY_DELAY_MS = 30_000;

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      retryDelay: (attempt, error) =>
        isDataProviderBusy(error)
          ? Math.min(error.retryAfterSeconds * 1000, MAX_BUSY_RETRY_DELAY_MS)
          : Math.min(1000 * 2 ** attempt, 30_000),
      staleTime: 60_000,
    },
  },
}); // v2

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <ScreenerProvider>
        <App />
      </ScreenerProvider>
    </QueryClientProvider>
  </StrictMode>,
);
