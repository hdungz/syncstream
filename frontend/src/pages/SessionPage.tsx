import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import type { FormEvent } from "react";
import { api } from "../api/client";
import type { Model } from "../api/client";
import { useAuth } from "../hooks/useAuth";
import { useResource } from "../hooks/useResource";
import { useSessionStatus } from "../hooks/useSessionStatus";
import { AppError, errorMessage } from "../lib/errors";
import {
  dateTime,
  isoToVietnamInput,
  timestamp,
  vietnamDateToIso,
} from "../lib/format";
import { BroadcastPanel } from "../components/BroadcastPanel";
import { ChatPanel } from "../components/ChatPanel";
import { Dialog } from "../components/Dialog";
import { ErrorNotice, Loading } from "../components/Feedback";
import { LivePlayer, PlayerPlaceholder } from "../components/LivePlayer";
import { Trail } from "../components/Trail";
import { ReplayPlayer } from "../components/ReplayPlayer";
import { StatusBadges } from "../components/StatusBadges";
import { StudyMaterials } from "../components/StudyMaterials";

function LiveClock({ since }: { since: string }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  // Đếm từ lần đầu IVS báo bắt đầu phát (live_at); OBS phát lại sau khi rớt mạng không đặt lại đồng hồ.
  return (
    <span className="live-clock">
      <span>TRỰC TIẾP</span>
      <time title="Thời gian từ lúc bắt đầu phát">
        {timestamp(
          Math.max(0, Math.floor((now - new Date(since).getTime()) / 1000)),
        )}
      </time>
    </span>
  );
}

function EndSessionButton({
  sessionId,
  onEnded,
}: {
  sessionId: string;
  onEnded: (status: Model<"Status">) => void;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function confirm() {
    setBusy(true);
    setError("");
    try {
      onEnded(await api.endSession(sessionId));
      setOpen(false);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <button
        type="button"
        className="button danger"
        onClick={() => setOpen(true)}
      >
        Kết thúc buổi học
      </button>
      {open && (
        <Dialog title="Kết thúc buổi học?" onClose={() => setOpen(false)}>
          <p>
            Luồng phát sẽ dừng và không thể phát tiếp vào buổi này. Bản ghi sẽ
            được lưu để xem lại.
          </p>
          <ErrorNotice message={error} />
          <div className="dialog-actions">
            <button
              type="button"
              className="button ghost"
              onClick={() => setOpen(false)}
              disabled={busy}
            >
              Tiếp tục dạy
            </button>
            <button
              type="button"
              className="button danger"
              onClick={() => void confirm()}
              disabled={busy}
            >
              {busy ? "Đang kết thúc…" : "Kết thúc buổi học"}
            </button>
          </div>
        </Dialog>
      )}
    </>
  );
}

type SessionMeta = { title: string; scheduled_at: string };

/** Giáo viên sửa tiêu đề, giờ dự kiến (PATCH /sessions/{id}). */
function EditSessionButton({
  sessionId,
  meta,
  onSaved,
}: {
  sessionId: string;
  meta: SessionMeta;
  onSaved: (meta: SessionMeta) => void;
}) {
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState(meta.title);
  const [scheduled, setScheduled] = useState(
    isoToVietnamInput(meta.scheduled_at),
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  function show() {
    setTitle(meta.title);
    setScheduled(isoToVietnamInput(meta.scheduled_at));
    setError("");
    setOpen(true);
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (!title.trim()) throw new AppError("Vui lòng nhập tiêu đề buổi học.");
      const saved = await api.updateSession(sessionId, {
        title: title.trim(),
        scheduled_at: vietnamDateToIso(scheduled),
      });
      onSaved({ title: saved.title, scheduled_at: saved.scheduled_at });
      setOpen(false);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <button type="button" className="button secondary" onClick={show}>
        Sửa buổi học
      </button>
      {open && (
        <Dialog title="Sửa buổi học" onClose={() => setOpen(false)}>
          <ErrorNotice message={error} />
          <form className="form-stack" onSubmit={(event) => void submit(event)}>
            <label>
              Tiêu đề
              <input
                required
                maxLength={200}
                value={title}
                onChange={(event) => setTitle(event.target.value)}
              />
            </label>
            <label>
              Thời gian dự kiến
              <input
                type="datetime-local"
                required
                value={scheduled}
                onChange={(event) => setScheduled(event.target.value)}
                aria-describedby="edit-schedule-hint"
              />
              <span className="field-hint" id="edit-schedule-hint">
                Theo giờ Việt Nam (UTC+7).
              </span>
            </label>
            <div className="dialog-actions">
              <button
                type="button"
                className="button secondary"
                onClick={() => setOpen(false)}
                disabled={busy}
              >
                Hủy
              </button>
              <button className="button" disabled={busy}>
                {busy ? "Đang lưu…" : "Lưu"}
              </button>
            </div>
          </form>
        </Dialog>
      )}
    </>
  );
}

/**
 * Giáo viên xóa buổi học (DELETE /sessions/{id}). Buổi chưa phát: xóa hẳn cùng kênh phát và phòng chat.
 * Buổi đã có bản ghi: ẩn khỏi lớp, bản ghi gốc vẫn được giữ. Đang phát: API trả 409, hiện lời nhắc kết thúc trước.
 */
function DeleteSessionButton({
  sessionId,
  classId,
  status,
}: {
  sessionId: string;
  classId: string;
  status: Model<"Status">;
}) {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const recorded = status.recording_status !== "NONE";
  async function confirm() {
    setBusy(true);
    setError("");
    try {
      await api.deleteSession(sessionId);
      navigate(`/classes/${classId}/sessions`, { replace: true });
    } catch (err) {
      setError(
        err instanceof AppError && err.status === 409
          ? status.session_status === "LIVE"
            ? "Buổi học đang phát. Hãy kết thúc buổi học trước khi xóa."
            : "Bản ghi đang được lưu. Vui lòng thử lại sau ít phút."
          : errorMessage(err),
      );
      setBusy(false);
    }
  }
  return (
    <>
      <button
        type="button"
        className="button ghost"
        onClick={() => {
          setError("");
          setOpen(true);
        }}
      >
        Xóa buổi học
      </button>
      {open && (
        <Dialog title="Xóa buổi học?" onClose={() => setOpen(false)}>
          <p>
            {recorded
              ? "Buổi học sẽ biến mất khỏi lớp, kể cả bản xem lại, bản ghi lời và kết quả tìm kiếm. Bản ghi gốc vẫn được lưu trữ."
              : "Buổi học chưa phát nên sẽ bị xóa hẳn cùng khóa phát và phòng trò chuyện."}
          </p>
          <ErrorNotice message={error} />
          <div className="dialog-actions">
            <button
              type="button"
              className="button secondary"
              onClick={() => setOpen(false)}
              disabled={busy}
            >
              Hủy
            </button>
            <button
              type="button"
              className="button danger"
              onClick={() => void confirm()}
              disabled={busy}
            >
              {busy ? "Đang xóa…" : "Xóa buổi học"}
            </button>
          </div>
        </Dialog>
      )}
    </>
  );
}

function SessionContent({
  session,
  classroom,
}: {
  session: Model<"SessionOut">;
  classroom?: Model<"ClassOut">;
}) {
  const { user } = useAuth();
  const { status, error, replace } = useSessionStatus(
    session.id,
    session.status,
  );
  const teacher = user?.role === "teacher" && classroom?.my_role === "teacher";
  const ready = status.processing_status === "READY";
  const [meta, setMeta] = useState<SessionMeta>({
    title: session.title,
    scheduled_at: session.scheduled_at,
  });
  const info = (
    <header className="session-info">
      <h1>{meta.title}</h1>
      <p className="muted">
        <Link to={`/classes/${session.class_id}`}>
          {classroom?.name || "Quay lại lớp học"}
        </Link>
        <time dateTime={meta.scheduled_at}>{dateTime(meta.scheduled_at)}</time>
      </p>
      <StatusBadges status={status} />
      {teacher && (
        <div className="session-actions">
          {status.session_status !== "ENDED" && (
            <EndSessionButton sessionId={session.id} onEnded={replace} />
          )}
          <EditSessionButton
            sessionId={session.id}
            meta={meta}
            onSaved={setMeta}
          />
          {status.session_status !== "LIVE" && (
            <DeleteSessionButton
              sessionId={session.id}
              classId={session.class_id}
              status={status}
            />
          )}
        </div>
      )}
    </header>
  );
  if (ready)
    return (
      <div className="ready-page">
        <Trail
          items={[
            { label: "Lớp học", to: "/" },
            {
              label: classroom?.name || "Lớp học",
              to: `/classes/${session.class_id}`,
            },
            { label: meta.title },
          ]}
        />
        {info}
        <ErrorNotice message={error} />
        {/* Buổi đã kết thúc: phòng chat bị xóa sau khi ghi hình xong (S2.09), nên không hiện khung trò chuyện. */}
        <StudyMaterials sessionId={session.id} />
      </div>
    );
  return (
    <div
      className={`watch-grid${status.session_status === "ENDED" ? " no-chat" : ""}`}
    >
      <section className="watch-main" aria-label="Bài giảng">
        <div className="session-player">
          {status.session_status === "LIVE" ? (
            <>
              <LivePlayer
                sessionId={session.id}
                online={status.stream_online}
              />
              {status.live_at && status.stream_online && (
                <LiveClock since={status.live_at} />
              )}
            </>
          ) : status.recording_status === "RECORDED" ? (
            // FR-09: xem lại ngay khi ghi hình xong, trước khi có nội dung AI.
            <ReplayPlayer sessionId={session.id} />
          ) : (
            <PlayerPlaceholder
              title={
                status.session_status === "ENDED"
                  ? "Buổi học đã kết thúc"
                  : "Buổi học chưa bắt đầu"
              }
              subtitle={
                status.recording_status === "RECORDING"
                  ? "Đang lưu bản ghi, video sẽ có sau ít phút."
                  : status.session_status === "ENDED"
                    ? "Buổi học này không có bản ghi."
                    : "Đang chờ giáo viên bắt đầu phát."
              }
            />
          )}
        </div>
        {info}
        <ErrorNotice message={error} />
        {teacher && status.session_status !== "ENDED" && (
          <BroadcastPanel sessionId={session.id} />
        )}
        {status.processing_status === "PROCESSING" && (
          <p className="notice" role="status">
            Đang xử lý bài giảng. Tóm tắt, chương và bản ghi lời sẽ xuất hiện
            khi sẵn sàng.
          </p>
        )}
        {status.processing_status === "FAILED" && (
          <p className="notice error" role="status">
            Chưa thể xử lý nội dung bài giảng. Vui lòng liên hệ giáo viên.
          </p>
        )}
        {status.recording_status === "RECORDING_FAILED" && (
          <p className="notice error" role="status">
            Ghi hình không thành công. Vui lòng liên hệ giáo viên.
          </p>
        )}
      </section>
      {user && status.session_status !== "ENDED" && (
        <ChatPanel sessionId={session.id} userId={user.id} teacher={teacher} />
      )}
    </div>
  );
}

export function SessionPage() {
  const { id = "" } = useParams();
  const load = useCallback(
    async (signal: AbortSignal) => {
      const [session, classes] = await Promise.all([
        api.session(id, signal),
        api.classes(signal),
      ]);
      return {
        session,
        classroom: classes.find(
          (classroom) => classroom.id === session.class_id,
        ),
      };
    },
    [id],
  );
  const { data, error, loading, retry } = useResource(load);
  return (
    <>
      <ErrorNotice message={error} retry={retry} />
      {loading && <Loading>Đang tải buổi học…</Loading>}
      {data && <SessionContent key={data.session.id} {...data} />}
    </>
  );
}
