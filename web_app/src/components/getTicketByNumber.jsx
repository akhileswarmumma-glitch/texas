import { useEffect, useRef, useState } from "react";
import { FiX } from "react-icons/fi";
import { useUser } from "../context/UserContext.jsx";
import { useTranslation } from "react-i18next";

const formatTicketResponse = (data, t) => {
  if (typeof data === "string") return data;

  const value = (key) => {
    const item = data?.[key];
    if (item === null || item === undefined || item === "") return "";
    return typeof item === "object" ? JSON.stringify(item) : String(item);
  };

  const ticketNumber = value("ticket_number") || "Unknown";
  const status = value("status");
  const state = value("state") || (
    status && data?.has_resolution === false
      ? t("tickets.fields.no_resolution", { status })
      : status
  );
  const impactUrgencySeverity = ["impact", "urgency", "severity"]
    .map(value)
    .filter(Boolean)
    .join(" / ");

  const fields = [
    [t("tickets.fields.short_description"), value("short_description") || value("ticket_description")],
    [t("tickets.fields.priority"), value("priority")],
    [t("tickets.fields.impact_urgency_severity"), impactUrgencySeverity],
    [t("tickets.fields.assignment_group"), value("assignment_group")],
    [t("tickets.fields.opened_by_caller"), [value("opened_by"), value("caller")].filter(Boolean).join(" / ")],
    [t("tickets.fields.opened_at"), value("opened_at")],
    [t("tickets.fields.current_assignee"), value("current_assignee")],
    [t("tickets.fields.state"), state],
    [t("tickets.fields.child_incidents"), value("child_incidents")],
  ].filter(([, fieldValue]) => fieldValue);

  const lines = [`## ${t("tickets.fields.incident", { ticketNumber })}`];
  if (status) lines.push(`**${t("tickets.fields.status")}:** ${status}`);
  const lastUpdate = value("last_update") || value("lastUpdate");
  if (lastUpdate) lines.push(`**${t("tickets.fields.last_update")}:** ${lastUpdate}`);
  if (fields.length) {
    lines.push("", ...fields.map(([label, fieldValue]) => `- **${label}:** ${fieldValue}`));
  }

  return lines.join("\n");
};

export default function TicketLookupModal({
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
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const { handleLogout } = useUser();
  const inputRef = useRef(null);
  const API_BASE = (import.meta.env.VITE_API_BASE || "").replace(/\/+$/, "");
//   const TICKET_API = API_BASE
//     ? `${API_BASE}/ticket/get_ticket_by_number`
//     : "/ticket/get_ticket_by_number";

  const TICKET_API = "http://127.0.0.1:8000/get_ticket_by_number"

  useEffect(() => {
    if (isOpen) {
      setTicketNumber("");
      setError("");
      setTimeout(() => inputRef.current?.focus(), 50);
    }
  }, [isOpen]);

  if (!isOpen) return null;

  const handleSubmit = async (e) => {
    e.preventDefault();
    const trimmed = ticketNumber.trim();
    if (!trimmed) {
      setError(t("tickets.empty_ticket_number"));
      return;
    }
    if (!/^(?:RITM|INC)[A-Za-z0-9]+$/i.test(trimmed)) {
      setError(t("tickets.invalid_ticket_number"));
      return;
    }

    setSubmitting(true);
    setError("");

    try {
      const userMessage = t("tickets.lookup_user_message", { ticketNumber: trimmed });
      const requestConversationId =
        (await getConversationId?.()) || conversationId || "";
      const response = await fetch(TICKET_API, {
        method: "POST", // Change to "GET" with query param if your backend expects GET
        headers: {
          "Content-Type": "application/json",
        },
        credentials: "include",
        body: JSON.stringify({
          ticket_number: trimmed,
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
        const errMsg =
          typeof data === "object" && data !== null
            ? data.detail || data.message || data.error || t("tickets.fetch_failed")
            : String(data || t("tickets.fetch_failed"));
        const err = new Error(errMsg);
        err.status = response.status;
        if (response.status === 401) {
          await handleLogout();
          return;
        }
        if (response.status === 403) {
          throw new Error("Access denied");
        }
        throw err;
      }

      onResponseMetadata?.(data);

      const responseData =
        typeof data === "object" && data !== null
          ? data.response || data.message || data.answer || data
          : data;
      const formattedResponse = formatTicketResponse(responseData, t);

      onSuccess(trimmed, formattedResponse, userMessage, requestConversationId);
      onClose();
    } catch (err) {
      if (err.status === 401) {
        handleLogout();
      } else if (err.status === 403) {
        setError(err.message || t("tickets.access_denied_lookup"));
      } else if (err.status === 404) {
        setError(err.message || t("tickets.not_found"));
      } else {
        setError(err.message || t("tickets.fetch_unavailable"));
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
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-4 flex items-center justify-between">
          <h3 className="text-lg font-extrabold text-[var(--maroon-primary)]">
            {t("tickets.lookup_title")}
          </h3>
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close popup"
            className="rounded-full p-1 text-gray-500 hover:bg-black/5 hover:text-gray-800 cursor-pointer"
          >
            <FiX size={18} />
          </button>
        </div>
        <p className="-mt-2 mb-4 text-sm text-[var(--text-muted)]">
          {t("tickets.lookup_description")}
        </p>

        <form onSubmit={handleSubmit} className="flex flex-col gap-4">
          <div>
            <label
              htmlFor="ticket-number-input"
              className="mb-1.5 block text-xs font-bold uppercase tracking-wide text-[var(--secondary-contrast)]"
            >
              {t("tickets.ticket_number")} <span className="text-[var(--danger-default)]">*</span>
            </label>
            <input
              ref={inputRef}
              id="ticket-number-input"
              type="text"
              value={ticketNumber}
              required
              maxLength={15}
              aria-invalid={Boolean(error)}
              aria-describedby={error ? "ticket-number-error" : undefined}
              disabled={submitting}
              onChange={(e) => {
                setTicketNumber(e.target.value);
                setError("");
              }}
              placeholder={t("tickets.ticket_number_placeholder")}
              className="w-full rounded-xl border border-emerald-800 bg-[#f6f1e6] px-3.5 py-2.5 text-sm text-[var(--secondary-contrast)] placeholder:text-[var(--text-muted)] focus:outline-none focus:ring-2 focus:ring-[var(--primary-default)]"
            />
            {error && (
              <p id="ticket-number-error" className="mt-1.5 text-xs font-semibold text-[var(--danger-default)]">
                {error}
              </p>
            )}
          </div>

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
              disabled={submitting || !ticketNumber.trim()}
              className="rounded-xl bg-[var(--maroon-primary)] px-4 py-2 text-xs font-bold text-white hover:opacity-90 cursor-pointer disabled:cursor-not-allowed disabled:opacity-50"
            >
              {submitting ? t("tickets.fetching") : t("tickets.submit")}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}