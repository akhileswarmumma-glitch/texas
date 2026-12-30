import { useEffect, useRef, useState } from "react";
import { FiX } from "react-icons/fi";
import { useUser } from "../context/UserContext.jsx";
import { useTranslation } from "react-i18next";

const API_BASE = (import.meta.env.VITE_API_BASE || "").replace(/\/+$/, "");
// const UPDATE_TICKET_API = API_BASE
//   ? `${API_BASE}/ticket/update_ticket`
//   : "/ticket/update_ticket";

const UPDATE_TICKET_API = "http://127.0.0.1:8000/update_ticket"
export default function UpdateTicketModal({
  isOpen,
  onClose,
  onSuccess,
  conversationId = "",
  getConversationId,
  getInteractionId,
  getPreviousResponseId,
  onResponseMetadata,
}) {
  const { t } = useTranslation();
  const [ticketNumber, setTicketNumber] = useState("");
  const [comments, setComments] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const { handleLogout } = useUser();
  const ticketInputRef = useRef(null);

  useEffect(() => {
    if (!isOpen) return;
    setTicketNumber("");
    setComments("");
    setError("");
    setTimeout(() => ticketInputRef.current?.focus(), 50);
  }, [isOpen]);

  if (!isOpen) return null;

  const handleSubmit = async (event) => {
    event.preventDefault();
    const normalizedTicket = ticketNumber.trim();
    const normalizedComments = comments.trim();

    if (!/^(?:RITM|INC)[A-Za-z0-9]+$/i.test(normalizedTicket)) {
      setError(t("tickets.invalid_ticket_number"));
      return;
    }
    if (!normalizedComments) {
      setError(t("tickets.empty_comment"));
      return;
    }

    setSubmitting(true);
    setError("");

    const userMessage = t("tickets.update_user_message", {
      ticketNumber: normalizedTicket,
      comments: normalizedComments,
    });
    try {
      const requestConversationId =
        (await getConversationId?.()) || conversationId || "";
      const response = await fetch(UPDATE_TICKET_API, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({
          ticket_number: normalizedTicket,
          comments: normalizedComments,
          user_message: userMessage,
          conversation_id: requestConversationId,
          interaction_id: getInteractionId?.() || "",
          previous_response_id: getPreviousResponseId?.() || "",
        }),
      });

      const contentType = response.headers.get("content-type") || "";
      const data = contentType.includes("application/json")
        ? await response.json()
        : await response.text();

      if (!response.ok) {
        const message =
          typeof data === "object" && data !== null
            ? data.detail || data.message || data.error || t("tickets.update_failed")
            : String(data || t("tickets.update_failed"));
        const requestError = new Error(message);
        requestError.status = response.status;
        throw requestError;
      }

      onResponseMetadata?.(data);
      onSuccess(
        normalizedTicket,
        normalizedComments,
        t("tickets.update_success", { comments: normalizedComments }),
        userMessage,
        requestConversationId,
      );
      onClose();
    } catch (requestError) {
      if (requestError.status === 401) {
        await handleLogout?.();
      } else if (requestError.status === 403) {
        setError(t("tickets.access_denied_update"));
      } else if (requestError.status === 404) {
        setError(t("tickets.not_found"));
      } else {
        setError(requestError.message || t("tickets.update_unavailable"));
      }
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
            aria-label="Close popup"
            className="cursor-pointer rounded-full p-1 text-gray-500 hover:bg-black/5 hover:text-gray-800"
          >
            <FiX size={18} />
          </button>
        </div>
        <p className="-mt-2 mb-4 text-sm text-[var(--text-muted)]">
          {t("tickets.update_description")}
        </p>

        <form onSubmit={handleSubmit} className="flex flex-col gap-4">
          <div>
            <label
              htmlFor="update-ticket-number"
              className="mb-1.5 block text-xs font-bold uppercase tracking-wide text-[var(--secondary-contrast)]"
            >
              {t("tickets.ticket_number")} <span className="text-[var(--danger-default)]">*</span>
            </label>
            <input
              ref={ticketInputRef}
              id="update-ticket-number"
              type="text"
              value={ticketNumber}
              required
              maxLength={15}
              disabled={submitting}
              aria-invalid={Boolean(error && !/^(?:RITM|INC)[A-Za-z0-9]+$/i.test(ticketNumber.trim()))}
              onChange={(event) => {
                setTicketNumber(event.target.value);
                setError("");
              }}
              placeholder={t("tickets.ticket_number_placeholder")}
              className="w-full rounded-xl border border-emerald-800 bg-[#f6f1e6] px-3.5 py-2.5 text-sm text-[var(--secondary-contrast)] placeholder:text-[var(--text-muted)] focus:outline-none focus:ring-2 focus:ring-[var(--primary-default)]"
            />
          </div>
          <div>
            <label
              htmlFor="update-ticket-comments"
              className="mb-1.5 block text-xs font-bold uppercase tracking-wide text-[var(--secondary-contrast)]"
            >
              {t("tickets.comment")} <span className="text-[var(--danger-default)]">*</span>
            </label>
            <textarea
              id="update-ticket-comments"
              value={comments}
              required
              rows={4}
              disabled={submitting}
              onChange={(event) => {
                setComments(event.target.value);
                setError("");
              }}
              placeholder={t("tickets.comment_placeholder")}
              className="w-full resize-y rounded-xl border border-emerald-800 bg-[#f6f1e6] px-3.5 py-2.5 text-sm text-[var(--secondary-contrast)] placeholder:text-[var(--text-muted)] focus:outline-none focus:ring-2 focus:ring-[var(--primary-default)]"
            />
            {error && (
              <p className="mt-1.5 text-xs font-semibold text-[var(--danger-default)]" role="alert">
                {error}
              </p>
            )}
          </div>
          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={onClose}
              disabled={submitting}
              className="cursor-pointer rounded-xl border border-gray-300 bg-white px-4 py-2 text-xs font-bold text-gray-700 hover:bg-gray-100 disabled:opacity-50"
            >
              {t("tickets.cancel")}
            </button>
            <button
              type="submit"
              disabled={submitting || !ticketNumber.trim() || !comments.trim()}
              className="cursor-pointer rounded-xl bg-[var(--maroon-primary)] px-4 py-2 text-xs font-bold text-white hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {submitting ? t("tickets.updating") : t("tickets.update_button")}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
