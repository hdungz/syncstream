import { useCallback } from "react";
import { api } from "../api/client";
import type { Model } from "../api/client";
import { useResource } from "./useResource";

export type ClassSession = Model<"SessionSummary"> & {
  classroom: Model<"ClassOut">;
};

/** Mọi lớp của người dùng cùng các buổi học của từng lớp (gọi song song), cho bảng điều khiển và lịch chung. */
export function useAllSessions() {
  const load = useCallback(async (signal: AbortSignal) => {
    const classes = await api.classes(signal);
    const lists = await Promise.all(
      classes.map((classroom) => api.sessions(classroom.id, signal)),
    );
    const sessions: ClassSession[] = lists.flatMap((list, i) =>
      list.map((session) => ({ ...session, classroom: classes[i] })),
    );
    return { classes, sessions };
  }, []);
  return useResource(load);
}
