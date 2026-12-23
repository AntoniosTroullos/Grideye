// The signed-in person (GET /api/auth/me), for the sidebar.
// This module has no server-only and no client-only import.
import { queryOptions } from "@tanstack/react-query";
import { z } from "zod";
import { queryKeys } from "./keys";

export const personSchema = z.object({ name: z.string(), title: z.string() });
export type Person = z.infer<typeof personSchema>;

export const personQueries = {
  current: () =>
    queryOptions({
      queryKey: queryKeys.person.current(),
      queryFn: async ({ signal }): Promise<Person> => {
        const response = await fetch("/api/auth/me", { signal });
        if (!response.ok) throw new Error(`The account answered HTTP ${response.status}.`);
        return personSchema.parse(await response.json());
      },
      staleTime: Number.POSITIVE_INFINITY,
    }),
};
