import { useState } from "react";

export function CopyField({
  label,
  value,
  secret = false,
}: {
  label: string;
  value: string;
  secret?: boolean;
}) {
  const [revealed, setRevealed] = useState(false);
  const [feedback, setFeedback] = useState("");
  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setFeedback("Đã sao chép");
    } catch {
      setFeedback("Chưa sao chép được. Hãy chọn và sao chép thủ công.");
    }
  }
  return (
    <div className="copy-field">
      <label>
        {label}
        <input
          aria-label={label}
          type={secret && !revealed ? "password" : "text"}
          readOnly
          value={value}
          autoComplete="off"
          spellCheck={false}
        />
      </label>
      <div className="inline-actions">
        {secret && (
          <button
            className="text-button"
            type="button"
            aria-pressed={revealed}
            onClick={() => setRevealed(!revealed)}
          >
            {revealed ? "Ẩn khóa" : "Hiện khóa"}
          </button>
        )}
        <button
          className="text-button"
          type="button"
          onClick={() => void copy()}
        >
          Sao chép
        </button>
        <span className="muted small" role="status">
          {feedback}
        </span>
      </div>
    </div>
  );
}
