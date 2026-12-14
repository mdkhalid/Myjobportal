import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { getAccessToken } from "./api";
import { queryClient } from "./query-client";

export function useUserEvents(enabled: boolean) {
  const client = useQueryClient();

  useEffect(() => {
    if (!enabled) return;
    const token = getAccessToken();
    if (!token) return;

    const source = new EventSource(`/api/v1/notifications/stream?token=${encodeURIComponent(token)}`);

    const invalidate = () => {
      void client.invalidateQueries({ queryKey: ["matches"] });
      void client.invalidateQueries({ queryKey: ["notifications"] });
      void client.invalidateQueries({ queryKey: ["generations"] });
      void client.invalidateQueries({ queryKey: ["applications"] });
      void client.invalidateQueries({ queryKey: ["resumes"] });
      void client.invalidateQueries({ queryKey: ["batches"] });
      void client.invalidateQueries({ queryKey: ["batch"] });
      void client.invalidateQueries({ queryKey: ["preferences"] });
      void client.invalidateQueries({ queryKey: ["skill-gaps"] });
    };

    const events = [
      "task.progress",
      "task.failed",
      "resume.parsed",
      "matches.ready",
      "generation.succeeded",
      "generation.failed",
      "batch.completed",
      "batch.item_progress",
      "batch.handoff_required",
    ];

    const handler = () => invalidate();
    for (const name of events) source.addEventListener(name, handler);
    source.onerror = () => {
      // EventSource auto-reconnects; polling fallbacks cover long outages.
    };

    return () => {
      for (const name of events) source.removeEventListener(name, handler);
      source.close();
    };
  }, [client, enabled]);
}

export function invalidateAll() {
  void queryClient.invalidateQueries();
}
