// The stored chats of the Scenario Builder in the browser: the full history of the start
// page, and the call that deletes one chat ("Delete scenario" on its page, a mutation). TanStack Query
// with the central key factory; Zod checks the answer.
import { type ScenarioChatListItem, scenarioChatListSchema } from "@grideye/shared";
import { queryOptions } from "@tanstack/react-query";
import { z } from "zod";
import { queryKeys } from "./keys";
import { ScenarioApiError } from "./scenarios";

const errorBodySchema = z.object({ error: z.string() });
const deletedSchema = z.object({ deleted: z.boolean(), runs: z.number().int().min(0) });

export const scenarioChatApi = {
  /**
   * Deletes one chat with the engine runs that only this chat has. `deleted` is false when the chat was
   * not stored (nothing to delete).
   */
  remove: async (id: string): Promise<z.infer<typeof deletedSchema>> => {
    const response = await fetch(`/api/scenario-chats/${id}`, { method: "DELETE" });
    if (!response.ok) {
      const body = errorBodySchema.safeParse(await response.json().catch(() => null));
      throw new ScenarioApiError(
        body.success ? body.data.error : `The delete answered HTTP ${response.status}.`,
        response.status,
      );
    }
    return deletedSchema.parse(await response.json());
  },
};

export const scenarioChatQueries = {
  /** All stored chats, the newest change first. A new chat can come at any time: no stale time. */
  list: () =>
    queryOptions({
      queryKey: queryKeys.scenarioChats.list(),
      queryFn: async ({ signal }): Promise<ScenarioChatListItem[]> => {
        const response = await fetch("/api/scenario-chats", { signal });
        if (!response.ok) {
          const body = errorBodySchema.safeParse(await response.json().catch(() => null));
          throw new ScenarioApiError(
            body.success ? body.data.error : `The history answered HTTP ${response.status}.`,
            response.status,
          );
        }
        return scenarioChatListSchema.parse(await response.json()).items;
      },
      staleTime: 0,
    }),
};
