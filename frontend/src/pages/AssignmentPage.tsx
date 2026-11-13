import { useCallback, useState } from "react";
import type { FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { api, uploadFile, UPLOAD_ACCEPT } from "../api/client";
import type { Model } from "../api/client";
import { EmptyState, ErrorNotice, Loading } from "../components/Feedback";
import { Icon } from "../components/Icon";
import { openFile } from "../components/Modules";
import { useResource } from "../hooks/useResource";
import { AppError, errorMessage } from "../lib/errors";
import { dateTime, fileSize } from "../lib/format";
import { useClass } from "./ClassPage";

type Item = Model<"ModuleItemOut">;
type Submission = Model<"SubmissionOut">;

/** Trang bài tập (S3): đề bài, hạn nộp, điểm; học sinh nộp bài, giáo viên chấm. */
export function AssignmentPage() {
  const { itemId = "" } = useParams();
  const { classroom, teacher } = useClass();
  const load = useCallback(
    async (signal: AbortSignal) => {
      const modules = await api.modules(classroom.id, signal);
      const item = modules
        .flatMap((m) => m.items)
        .find((i) => i.id === itemId && i.kind === "assignment");
      if (!item) throw new AppError("Không tìm thấy bài tập.", 404);
      return item;
    },
    [classroom.id, itemId],
  );
  const { data: item, error, loading, retry } = useResource(load);
  const [fileError, setFileError] = useState("");
  return (
    <section aria-labelledby="assignment-heading" className="assignment">
      <Link className="back-link small" to={`/classes/${classroom.id}`}>
        ← Học phần
      </Link>
      <ErrorNotice message={error} retry={retry} />
      {loading && <Loading>Đang tải bài tập…</Loading>}
      {item && (
        <>
          <header className="assignment-head">
            <span className="module-icon kind-assignment">
              <Icon name="assignment" size={20} />
            </span>
            <div>
              <h2 id="assignment-heading">{item.title}</h2>
              <p className="small muted">
                {item.due_at
                  ? `Hạn nộp ${dateTime(item.due_at)}`
                  : "Không có hạn nộp"}
                {item.points != null && ` · ${item.points} điểm`}
              </p>
            </div>
          </header>
          <article className="panel">
            <h3>Đề bài</h3>
            <p className="summary-text">
              {item.body || "Giáo viên chưa ghi đề bài."}
            </p>
            {item.file_name && (
              <button
                type="button"
                className="button secondary compact"
                onClick={() =>
                  void openFile(() => api.itemFile(item.id)).catch((reason) =>
                    setFileError(errorMessage(reason)),
                  )
                }
              >
                <Icon name="download" size={16} /> {item.file_name}
              </button>
            )}
            <ErrorNotice message={fileError} />
          </article>
          {teacher ? (
            <Submissions item={item} />
          ) : (
            <MySubmission
              classId={classroom.id}
              item={item}
              onSubmitted={retry}
            />
          )}
        </>
      )}
    </section>
  );
}

function MySubmission({
  classId,
  item,
  onSubmitted,
}: {
  classId: string;
  item: Item;
  onSubmitted: () => void;
}) {
  const sub = item.my_submission;
  const [editing, setEditing] = useState(!sub);
  const [text, setText] = useState(sub?.text ?? "");
  const [file, setFile] = useState<File>();
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      let ref: Model<"FileRef"> | undefined;
      if (file) {
        setBusy("Đang tải file lên…");
        ref = await uploadFile(classId, file, "submission", item.id);
      }
      if (!ref && !text.trim())
        throw new AppError("Bài nộp cần có chữ hoặc file.", 422);
      setBusy("Đang nộp bài…");
      await api.submit(item.id, {
        text: text.trim() || null,
        ...(ref ? { file: ref } : {}),
      });
      setEditing(false);
      onSubmitted();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy("");
    }
  }

  return (
    <article className="panel" aria-labelledby="my-submission-heading">
      <h3 id="my-submission-heading">Bài làm của bạn</h3>
      {sub && !editing && (
        <div className="submission-view">
          <p className="small muted">
            Đã nộp lúc {dateTime(sub.submitted_at)}
            {sub.late && <span className="badge danger">Nộp muộn</span>}
          </p>
          {sub.text && <p className="summary-text">{sub.text}</p>}
          {sub.file_name && (
            <button
              type="button"
              className="button secondary compact"
              onClick={() =>
                void openFile(() => api.submissionFile(sub.id)).catch(
                  (reason) => setError(errorMessage(reason)),
                )
              }
            >
              <Icon name="download" size={16} /> {sub.file_name}
            </button>
          )}
          {sub.graded_at ? (
            <div className="grade-box">
              <strong>
                {sub.grade != null
                  ? `Điểm: ${sub.grade}${item.points != null ? `/${item.points}` : ""}`
                  : "Đã có nhận xét"}
              </strong>
              {sub.feedback && <p>{sub.feedback}</p>}
            </div>
          ) : (
            <p className="small muted">Giáo viên chưa chấm.</p>
          )}
          <ErrorNotice message={error} />
          <button className="button secondary" onClick={() => setEditing(true)}>
            Nộp lại
          </button>
        </div>
      )}
      {editing && (
        <form className="form-stack" onSubmit={(event) => void submit(event)}>
          {sub && (
            <p className="small muted">
              Nộp lại sẽ thay bài cũ và xóa điểm, nhận xét cũ. Muốn giữ file thì
              chọn lại file.
            </p>
          )}
          <label>
            Trả lời
            <textarea
              rows={6}
              maxLength={20000}
              value={text}
              onChange={(event) => setText(event.target.value)}
              placeholder="Viết câu trả lời, hoặc chỉ đính kèm file."
            />
          </label>
          <label>
            File bài làm
            <input
              type="file"
              accept={UPLOAD_ACCEPT}
              onChange={(event) => setFile(event.target.files?.[0])}
            />
            <span className="field-hint">
              Tối đa 50 MB: PDF, Word, PowerPoint, Excel, ZIP, IPYNB, CSV, TXT,
              MD, PNG, JPG.
              {file && ` Đã chọn ${file.name} (${fileSize(file.size)}).`}
            </span>
          </label>
          <ErrorNotice message={error} />
          <div className="dialog-actions">
            {sub && (
              <button
                type="button"
                className="button secondary"
                onClick={() => setEditing(false)}
              >
                Hủy
              </button>
            )}
            <button className="button" disabled={!!busy}>
              {busy || (sub ? "Nộp lại" : "Nộp bài")}
            </button>
          </div>
        </form>
      )}
    </article>
  );
}

function Submissions({ item }: { item: Item }) {
  const load = useCallback(
    (signal: AbortSignal) => api.submissions(item.id, signal),
    [item.id],
  );
  const { data, error, loading, retry } = useResource(load);
  return (
    <article className="panel" aria-labelledby="submissions-heading">
      <h3 id="submissions-heading">
        Bài nộp {data && <span className="muted">({data.length})</span>}
      </h3>
      <ErrorNotice message={error} retry={retry} />
      {loading && <Loading>Đang tải bài nộp…</Loading>}
      {data && data.length === 0 && (
        <EmptyState title="Chưa có học sinh nào nộp bài.">
          <p className="small muted">
            Bài nộp sẽ hiện ở đây kèm file và ô chấm điểm.
          </p>
        </EmptyState>
      )}
      {data && data.length > 0 && (
        <ul className="submission-list">
          {data.map((sub) => (
            <SubmissionRow key={sub.id} item={item} initial={sub} />
          ))}
        </ul>
      )}
    </article>
  );
}

function SubmissionRow({ item, initial }: { item: Item; initial: Submission }) {
  const [sub, setSub] = useState(initial);
  const [grade, setGrade] = useState(initial.grade?.toString() ?? "");
  const [feedback, setFeedback] = useState(initial.feedback ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  return (
    <li className="submission">
      <div className="submission-head">
        <strong>{sub.student_name}</strong>
        <span className="small muted">
          {dateTime(sub.submitted_at)}
          {sub.late && <span className="badge danger">Nộp muộn</span>}
        </span>
      </div>
      {sub.text && <p className="summary-text">{sub.text}</p>}
      {sub.file_name && (
        <button
          type="button"
          className="button secondary compact"
          onClick={() =>
            void openFile(() => api.submissionFile(sub.id)).catch((reason) =>
              setError(errorMessage(reason)),
            )
          }
        >
          <Icon name="download" size={16} /> {sub.file_name}
          {sub.file_size ? ` (${fileSize(sub.file_size)})` : ""}
        </button>
      )}
      <form
        className="grade-form"
        aria-label={`Chấm bài của ${sub.student_name}`}
        onSubmit={(event) => {
          event.preventDefault();
          setBusy(true);
          setError("");
          setSaved(false);
          api
            .grade(sub.id, {
              grade: grade === "" ? null : Number(grade),
              feedback: feedback.trim() || null,
            })
            .then((updated) => {
              setSub(updated);
              setSaved(true);
            })
            .catch((reason) => setError(errorMessage(reason)))
            .finally(() => setBusy(false));
        }}
      >
        <label>
          Điểm{item.points != null && ` (tối đa ${item.points})`}
          <input
            type="number"
            min={0}
            max={item.points ?? 1000}
            step="0.25"
            value={grade}
            onChange={(event) => setGrade(event.target.value)}
          />
        </label>
        <label className="grow">
          Nhận xét
          <textarea
            rows={2}
            maxLength={5000}
            value={feedback}
            onChange={(event) => setFeedback(event.target.value)}
          />
        </label>
        <button className="button compact" disabled={busy}>
          {busy ? "Đang lưu…" : "Lưu điểm"}
        </button>
      </form>
      {saved && !error && <p className="small success-text">Đã lưu.</p>}
      <ErrorNotice message={error} />
    </li>
  );
}
