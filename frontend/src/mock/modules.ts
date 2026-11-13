// Giả lập Modules kiểu Canvas cho `npm run dev:mock` và test: lưu trong bộ nhớ, đủ hành vi chính của API thật.
import type { Model } from "../api/client";
import { AppError } from "../lib/errors";

type Module = Model<"ModuleOut">;
type Item = Model<"ModuleItemOut">;
type Submission = Model<"SubmissionOut">;

export const NOT_MATCHED = Symbol("not-matched");

let seq = 0;
const nextId = (prefix: string) => `${prefix}-${++seq}`;
const now = () => new Date().toISOString();
const due = new Date(Date.now() + 3 * 86400000).toISOString();

function item(
  moduleId: string,
  position: number,
  fields: Partial<Item> & Pick<Item, "kind" | "title">,
): Item {
  return {
    id: nextId("item"),
    module_id: moduleId,
    position,
    body: null,
    url: null,
    file_name: null,
    file_size: null,
    session_id: null,
    session_title: null,
    session_scheduled_at: null,
    due_at: null,
    points: null,
    my_submission: null,
    submission_count: null,
    ...fields,
  };
}

// Lớp "web" có sẵn mục để xem Modules; lớp "cloud" chưa có mục nên hiện học phần theo tuần.
const modules: Record<string, Module[]> = {
  web: [
    {
      id: "module-info",
      title: "Thông tin chung",
      position: 0,
      items: [
        item("module-info", 0, {
          kind: "text",
          title: "Nội quy lớp học",
          body: "Vào lớp đúng giờ, nộp bài trước hạn. Mọi câu hỏi gửi trong phần chat của buổi học.",
        }),
        item("module-info", 1, {
          kind: "link",
          title: "Tài liệu MDN về HTTP",
          url: "https://developer.mozilla.org/vi/docs/Web/HTTP",
        }),
      ],
    },
    {
      id: "module-week1",
      title: "Tuần 1: Xác thực",
      position: 1,
      items: [
        item("module-week1", 0, {
          kind: "file",
          title: "Slide bài giảng",
          file_name: "slide-tuan-1.pdf",
          file_size: 2_400_000,
        }),
        item("module-week1", 1, {
          kind: "session",
          title: "Xem lại buổi học",
          session_id: "processing",
          session_title: "Tuần 8: Xác thực và quản lý phiên",
          session_scheduled_at: new Date(Date.now() - 86400000).toISOString(),
        }),
        item("module-week1", 2, {
          kind: "assignment",
          title: "Bài tập 1: Đăng nhập bằng cookie phiên",
          body: "Viết luồng đăng nhập dùng cookie phiên HttpOnly, giải thích cách chống CSRF.",
          due_at: due,
          points: 10,
        }),
      ],
    },
  ],
};
const submissions: Record<string, Submission[]> = {};

function find(id: string): { module: Module; classId: string } | undefined {
  for (const [classId, list] of Object.entries(modules)) {
    const module = list.find((m) => m.id === id);
    if (module) return { module, classId };
  }
}
function findItem(id: string) {
  for (const [classId, list] of Object.entries(modules))
    for (const module of list) {
      const found = module.items.find((i) => i.id === id);
      if (found) return { item: found, module, classId };
    }
  throw new AppError("Không tìm thấy nội dung", 404);
}
function renumber<T extends { position: number }>(list: T[]) {
  list.forEach((row, index) => (row.position = index));
}
function move<T extends { position: number }>(
  list: T[],
  row: T,
  position: number,
) {
  list.splice(list.indexOf(row), 1);
  list.splice(Math.min(position, list.length), 0, row);
  renumber(list);
}
function view(classId: string, teacher: boolean): Module[] {
  return (modules[classId] ?? []).map((m) => ({
    ...m,
    items: m.items.map((i) => {
      if (i.kind !== "assignment") return i;
      const subs = submissions[i.id] ?? [];
      return teacher
        ? { ...i, submission_count: subs.length, my_submission: null }
        : {
            ...i,
            submission_count: null,
            my_submission:
              subs.find((s) => s.student_name === "Trần Hoàng Nam") ?? null,
          };
    }),
  }));
}
function requireTeacher(teacher: boolean) {
  if (!teacher)
    throw new AppError("Bạn không có quyền thực hiện thao tác này.", 403);
}

export function modulesRequest(
  url: string,
  method: string,
  body: unknown,
  teacher: boolean,
): unknown {
  const input = (body ?? {}) as Record<string, unknown>;
  let m = url.match(/^\/api\/classes\/([^/]+)\/modules$/);
  if (m) {
    const classId = m[1];
    if (method === "get") return view(classId, teacher);
    requireTeacher(teacher);
    const list = (modules[classId] ??= []);
    const created: Module = {
      id: nextId("module"),
      title: String(input.title),
      position: list.length,
      items: [],
    };
    list.push(created);
    return created;
  }
  m = url.match(/^\/api\/classes\/([^/]+)\/uploads$/);
  if (m) {
    if (input.purpose === "material") requireTeacher(teacher);
    return {
      url: "https://materials.invalid/upload",
      headers: {},
      key: `${input.purpose}/${m[1]}/${nextId("file")}/${String(input.file_name)}`,
    };
  }
  m = url.match(/^\/api\/modules\/([^/]+)(\/items)?$/);
  if (m) {
    requireTeacher(teacher);
    const found = find(m[1]);
    if (!found) throw new AppError("Không tìm thấy mục", 404);
    const { module, classId } = found;
    const list = modules[classId];
    if (m[2]) {
      const file = input.file as Model<"FileRef"> | undefined;
      const created = item(module.id, module.items.length, {
        ...(input as Partial<Item>),
        kind: input.kind as Item["kind"],
        title: String(input.title),
        file_name: file?.name ?? null,
        file_size: file ? 1_000_000 : null,
        session_title: input.session_id ? "Buổi học đã chọn" : null,
      });
      module.items.push(created);
      return created;
    }
    if (method === "delete") {
      list.splice(list.indexOf(module), 1);
      renumber(list);
      return undefined;
    }
    if (typeof input.title === "string") module.title = input.title;
    if (typeof input.position === "number") move(list, module, input.position);
    return view(classId, teacher);
  }
  m = url.match(/^\/api\/module-items\/([^/]+)(?:\/(.*))?$/);
  if (m) {
    const { item: found, module, classId } = findItem(m[1]);
    if (m[2] === "file")
      return { url: "https://example.edu.vn/tai-lieu.pdf", expires_at: now() };
    if (m[2] === "submissions") {
      requireTeacher(teacher);
      return submissions[found.id] ?? [];
    }
    if (m[2] === "submission") {
      if (teacher) throw new AppError("Chỉ học sinh của lớp nộp bài", 403);
      const file = input.file as Model<"FileRef"> | undefined;
      const list = (submissions[found.id] ??= []);
      const old = list.find((s) => s.student_name === "Trần Hoàng Nam");
      const sub: Submission = {
        id: old?.id ?? nextId("submission"),
        item_id: found.id,
        student_name: "Trần Hoàng Nam",
        text: (input.text as string) || null,
        file_name: file?.name ?? null,
        file_size: file ? 1_000_000 : null,
        submitted_at: now(),
        late: !!found.due_at && found.due_at < now(),
        grade: null,
        feedback: null,
        graded_at: null,
      };
      if (old) list.splice(list.indexOf(old), 1, sub);
      else list.push(sub);
      return sub;
    }
    requireTeacher(teacher);
    if (method === "delete") {
      module.items.splice(module.items.indexOf(found), 1);
      renumber(module.items);
      return undefined;
    }
    for (const key of ["title", "body", "url", "due_at", "points"] as const)
      if (key in input) (found as Record<string, unknown>)[key] = input[key];
    if (typeof input.module_id === "string" && input.module_id !== module.id) {
      const target = find(input.module_id)!.module;
      module.items.splice(module.items.indexOf(found), 1);
      renumber(module.items);
      target.items.push(found);
      found.module_id = target.id;
      renumber(target.items);
    }
    if (typeof input.position === "number") {
      const owner = find(found.module_id)!.module;
      move(owner.items, found, input.position);
    }
    return view(classId, teacher);
  }
  m = url.match(/^\/api\/submissions\/([^/]+)(\/file)?$/);
  if (m) {
    const sub = Object.values(submissions)
      .flat()
      .find((s) => s.id === m![1]);
    if (!sub) throw new AppError("Không tìm thấy bài nộp", 404);
    if (m[2])
      return { url: "https://example.edu.vn/bai-nop.pdf", expires_at: now() };
    requireTeacher(teacher);
    sub.grade = (input.grade as number | null) ?? null;
    sub.feedback = (input.feedback as string | null) ?? null;
    sub.graded_at = sub.grade !== null || sub.feedback ? now() : null;
    return sub;
  }
  return NOT_MATCHED;
}
