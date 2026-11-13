import { CalendarView } from "../components/CalendarView";
import { Trail } from "../components/Trail";
import { EmptyState, ErrorNotice, Loading } from "../components/Feedback";
import { useAllSessions } from "../hooks/useAllSessions";

/** Lịch chung của mọi lớp, mỗi lớp một màu. */
export function CalendarPage() {
  const { data, error, loading, retry } = useAllSessions();
  return (
    <>
      <Trail items={[{ label: "Lịch học" }]} />
      <div className="page-heading">
        <div>
          <h1>Lịch học</h1>
          <p className="muted">
            Các buổi học của mọi lớp, theo giờ Việt Nam (UTC+7).
          </p>
        </div>
      </div>
      <ErrorNotice message={error} retry={retry} />
      {loading && <Loading>Đang tải lịch…</Loading>}
      {data && data.classes.length === 0 && (
        <EmptyState title="Bạn chưa có lớp học nào.">
          <p className="small muted">Tạo hoặc tham gia lớp ở trang Lớp học.</p>
        </EmptyState>
      )}
      {data && data.classes.length > 0 && (
        <CalendarView sessions={data.sessions} />
      )}
    </>
  );
}
