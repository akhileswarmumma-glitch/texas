import { useEffect, useRef, useState } from "react";
import { FiX } from "react-icons/fi";
import { useTranslation } from "react-i18next";

export default function UpdateTicketModal({ isOpen, onClose, onSuccess }) {
  const { t } = useTranslation();
  const [ticketNumber, setTicketNumber] = useState("");
  const [comments, setComments] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const ticketInputRef = useRef(null);

  useEffect(() => {
    if (isOpen) {
      setTicketNumber("");
      setComments("");
      setError("");
      setTimeout(() => ticketInputRef.current?.focus(), 50);
    }
  }, [isOpen]);

  if (!isOpen) return null;

  const handleSubmit = async (event) => {
    event.preventDefault();

    const trimmedTicketNumber = ticketNumber.trim();
    const trimmedComments = comments.trim();

    if (!trimmedTicketNumber) {
      setError(t("tickets.ticket_number_required"));
      return;
    }

    if (!trimmedComments) {
      setError(t("tickets.comments_required"));
      return;
    }

    setSubmitting(true);
    setError("");

    try {
      const apiBase = "http://127.0.0.1:8000"
      const response = await fetch(`${apiBase}/update_ticket`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        credentials: "include",
        body: JSON.stringify({
          ticket_number: trimmedTicketNumber,
          comments: trimmedComments,
        }),
      });

      const contentType = response.headers.get("content-type") || "";
      const data = contentType.includes("application/json")
        ? await response.json()
        : await response.text();

      if (!response.ok) {
        const errorMessage =
          typeof data === "object" && data !== null
            ? data.detail || data.message || data.error || t("tickets.update_failed")
            : String(data || t("tickets.update_failed"));
        throw new Error(errorMessage);
      }

      const formattedResponse =
        typeof data === "string"
          ? data
          : data.response ||
            data.message ||
            data.answer ||
            `\`\`\`json\n${JSON.stringify(data, null, 2)}\n\`\`\``;

      onSuccess(trimmedTicketNumber, trimmedComments, formattedResponse);
      onClose();
    } catch (err) {
      setError(err.message || t("tickets.update_failed"));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 px-4 backdrop-blur-[1px]"
      onClick={onClose}
    >
      <div
        className="w-full max-w-md rounded-2xl border border-emerald-900/20 bg-[#faf5ea] p-6 text-[var(--secondary-contrast)] shadow-2xl"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="mb-4 flex items-center justify-between">
          <h3 className="text-lg font-extrabold text-[var(--maroon-primary)]">
            {t("tickets.update_title")}
          </h3>
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            aria-label={t("tickets.close")}
            className="rounded-full p-1 text-gray-500 hover:bg-black/5 hover:text-gray-800 cursor-pointer"
          >
            <FiX size={18} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="flex flex-col gap-4">
          <div>
            <label
              htmlFor="update-ticket-number-input"
              className="mb-1.5 block text-xs font-bold uppercase tracking-wide text-[var(--secondary-contrast)]"
            >
              {t("tickets.ticket_number")}
            </label>
            <input
              ref={ticketInputRef}
              id="update-ticket-number-input"
              type="text"
              value={ticketNumber}
              disabled={submitting}
              onChange={(event) => setTicketNumber(event.target.value)}
              placeholder="e.g. INC0012345"
              className="w-full rounded-xl border border-emerald-800 bg-[#f6f1e6] px-3.5 py-2.5 text-sm text-[var(--secondary-contrast)] placeholder:text-[var(--text-muted)] focus:outline-none focus:ring-2 focus:ring-[var(--primary-default)]"
            />
          </div>

          <div>
            <label
              htmlFor="update-ticket-comments-input"
              className="mb-1.5 block text-xs font-bold uppercase tracking-wide text-[var(--secondary-contrast)]"
            >
              {t("tickets.comments")}
            </label>
            <textarea
              id="update-ticket-comments-input"
              value={comments}
              disabled={submitting}
              onChange={(event) => setComments(event.target.value)}
              placeholder={t("tickets.comments_placeholder")}
              rows={5}
              className="w-full resize-none rounded-xl border border-emerald-800 bg-[#f6f1e6] px-3.5 py-2.5 text-sm text-[var(--secondary-contrast)] placeholder:text-[var(--text-muted)] focus:outline-none focus:ring-2 focus:ring-[var(--primary-default)]"
            />
          </div>

          {error && (
            <p className="text-xs font-semibold text-[var(--danger-default)]">
              {error}
            </p>
          )}

          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={onClose}
              disabled={submitting}
              className="rounded-xl border border-gray-300 bg-white px-4 py-2 text-xs font-bold text-gray-700 hover:bg-gray-100 cursor-pointer disabled:opacity-50"
            >
              {t("tickets.cancel")}
            </button>
            <button
              type="submit"
              disabled={submitting || !ticketNumber.trim() || !comments.trim()}
              className="rounded-xl bg-[var(--maroon-primary)] px-4 py-2 text-xs font-bold text-white hover:opacity-90 cursor-pointer disabled:cursor-not-allowed disabled:opacity-50"
            >
              {submitting ? t("tickets.updating") : t("tickets.submit")}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
