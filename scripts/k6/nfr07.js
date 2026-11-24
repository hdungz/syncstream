// NFR-07: 200 người dùng ảo trong 5 phút vào cùng một buổi đang phát (SRS 4, 8.1 E2(d)).
// Mỗi người dùng ảo: lấy token xem (playback) và token chat một lần, rồi hỏi /status mỗi 3 giây như web;
// cứ khoảng 60 giây lấy lại token xem. Chạy qua scripts/k6_run.py (truyền BASE, SESSION_ID, TOKENS).
import http from "k6/http";
import { check, sleep } from "k6";
import { Trend } from "k6/metrics";

const BASE = __ENV.BASE;
// Một buổi (SESSION_ID) hoặc nhiều buổi (SESSION_IDS, phân cách dấu phẩy): người dùng ảo thứ n vào buổi n % số buổi.
const SESSIONS = (__ENV.SESSION_IDS || __ENV.SESSION_ID).split(",");
const TOKENS = JSON.parse(__ENV.TOKENS);
const VUS = parseInt(__ENV.VUS || "200");
const HOLD = __ENV.HOLD || "3m"; // giữ tải; dài hơn (vd. 12m) để thấy autoscaling nhận tải

const playbackMs = new Trend("syncstream_playback_ms", true);
const chatMs = new Trend("syncstream_chat_token_ms", true);
const statusMs = new Trend("syncstream_status_ms", true);

export const options = {
  scenarios: {
    lop_hoc: {
      executor: "ramping-vus",
      startVUs: 0,
      stages: [
        { duration: "1m", target: VUS },
        { duration: HOLD, target: VUS },
        { duration: "1m", target: 0 },
      ],
      gracefulRampDown: "10s",
    },
  },
  thresholds: {
    http_req_duration: ["p(95)<500"],
    http_req_failed: ["rate<0.01"],
  },
  summaryTrendStats: ["avg", "min", "med", "p(90)", "p(95)", "p(99)", "max"],
};

function headers() {
  return { headers: { Authorization: `Bearer ${TOKENS[(__VU - 1) % TOKENS.length]}` } };
}

export default function () {
  const SESSION = SESSIONS[(__VU - 1) % SESSIONS.length];
  if (__ITER === 0 || __ITER % 20 === 0) {
    const p = http.get(`${BASE}/api/sessions/${SESSION}/playback`, headers());
    playbackMs.add(p.timings.duration);
    check(p, { "playback 200": (r) => r.status === 200 });
  }
  if (__ITER === 0) {
    const c = http.post(`${BASE}/api/sessions/${SESSION}/chat-token`, null, headers());
    chatMs.add(c.timings.duration);
    check(c, { "chat-token 200": (r) => r.status === 200 });
  }
  const s = http.get(`${BASE}/api/sessions/${SESSION}/status`, headers());
  statusMs.add(s.timings.duration);
  check(s, { "status 200": (r) => r.status === 200 });
  sleep(3);
}
