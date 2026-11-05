import { useCallback } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import type { Model } from "../api/client";
import { useAuth } from "../hooks/useAuth";
import { useResource } from "../hooks/useResource";
import { useSessionStatus } from "../hooks/useSessionStatus";
import { dateTime } from "../lib/format";
import { BroadcastPanel } from "../components/BroadcastPanel";
import { ChatPanel } from "../components/ChatPanel";
import { ErrorNotice, Loading } from "../components/Feedback";
import { LivePlayer, PlayerPlaceholder } from "../components/LivePlayer";
import { StatusBadges } from "../components/StatusBadges";
import { StudyMaterials } from "../components/StudyMaterials";

function SessionContent({
  session,
  classroom,
}: {
  session: Model<"SessionOut">;
  classroom?: Model<"ClassOut">;
}) {
  const { user } = useAuth();
  const { status, error } = useSessionStatus(session.id, session.status);
  const teacher = user?.role === "teacher" && classroom?.my_role === "teacher";
  return (
    <>
      <Link className="back-link" to={`/classes/${session.class_id}`}>
        ← {classroom?.name || "Quay lại lớp học"}
      </Link>
      <div className="page-heading session-page-heading">
        <div>
          <span className="eyebrow">{classroom?.name || "BUỔI HỌC"}</span>
          <h1>{session.title}</h1>
          <p className="muted">
            <time dateTime={session.scheduled_at}>
              {dateTime(session.scheduled_at)}
            </time>{" "}
            · Giờ Việt Nam
          </p>
          <StatusBadges status={status} />
        </div>
      </div>
      <ErrorNotice message={error} />
      {teacher && <BroadcastPanel sessionId={session.id} />}
      <div className="watch-grid">
        <section className="watch-main" aria-label="Bài giảng">
          {status.session_status === "LIVE" ? (
            <LivePlayer sessionId={session.id} />
          ) : (
            <PlayerPlaceholder
              title={
                status.session_status === "ENDED"
                  ? "Buổi học đã kết thúc"
                  : "Buổi học chưa bắt đầu"
              }
              subtitle={
                status.recording_status === "RECORDED"
                  ? "Bản xem lại sẽ có ở giai đoạn 2"
                  : status.session_status === "ENDED"
                    ? "Cảm ơn bạn đã tham gia. Nội dung bài giảng sẽ được cập nhật tại đây."
                    : "Bài giảng sẽ xuất hiện khi giảng viên bắt đầu phát trực tiếp."
              }
            />
          )}
          <div className="watch-caption">
            <span>
              <span aria-hidden="true">◎</span> Không gian bài giảng
            </span>
            <span>SyncStream · Lớp học của bạn</span>
          </div>
        </section>
        {user && (
          <ChatPanel
            sessionId={session.id}
            userId={user.id}
            teacher={teacher}
          />
        )}
      </div>
      {status.processing_status === "READY" && (
        <StudyMaterials sessionId={session.id} />
      )}
      {status.processing_status === "PROCESSING" && (
        <p className="notice" role="status">
          Đang xử lý bài giảng. Tóm tắt, chương và bản ghi lời sẽ xuất hiện khi
          sẵn sàng.
        </p>
      )}
      {status.processing_status === "FAILED" && (
        <p className="notice error" role="status">
          Chưa thể xử lý nội dung bài giảng. Vui lòng liên hệ giảng viên.
        </p>
      )}
      {status.recording_status === "RECORDING_FAILED" && (
        <p className="notice error">
          Ghi hình không thành công. Vui lòng liên hệ giảng viên để biết thêm
          thông tin.
        </p>
      )}
    </>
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
