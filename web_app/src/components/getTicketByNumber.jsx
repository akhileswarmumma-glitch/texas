import { useEffect, useRef, useState } from "react";
import { FiX } from "react-icons/fi";
import { useUser } from "../context/UserContext.jsx";

const formatTicketResponse = (data) => {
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
      ? `${status} (no resolution or close notes yet)`
      : status
  );
  const impactUrgencySeverity = ["impact", "urgency", "severity"]
    .map(value)
    .filter(Boolean)
    .join(" / ");

  const fields = [
    ["Short Description", value("short_description") || value("ticket_description")],
    ["Priority", value("priority")],
    ["Impact/Urgency/Severity", impactUrgencySeverity],
    ["Assignment Group", value("assignment_group")],
    ["Opened By / Caller", [value("opened_by"), value("caller")].filter(Boolean).join(" / ")],
    ["Opened At", value("opened_at")],
    ["Current Assignee", value("current_assignee")],
    ["State", state],
    ["Child Incidents", value("child_incidents")],
  ].filter(([, fieldValue]) => fieldValue);

  const lines = [`## Incident: ${ticketNumber}`];
  if (status) lines.push(`**Status:** ${status}`);
  const lastUpdate = value("last_update") || value("lastUpdate");
  if (lastUpdate) lines.push(`**Last Update:** ${lastUpdate}`);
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
  const [ticketNumber, setTicketNumber] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const { handleLogout } = useUser();
  const inputRef = useRef(null);
  const API_BASE = (import.meta.env.VITE_API_BASE || "").replace(/\/+$/, "");
  const TICKET_API = API_BASE
    ? `${API_BASE}/ticket/get_ticket_by_number`
    : "/ticket/get_ticket_by_number";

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
      setError("Please enter a ticket number.");
      return;
    }
    if (!/^(?:RITM|INC)[A-Za-z0-9]+$/i.test(trimmed)) {
      setError("Enter a valid ticket number starting with INC or RITM, with no spaces.");
      return;
    }

    setSubmitting(true);
    setError("");

    try {
      const userMessage = `Get ticket by number: ${trimmed}`;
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
            ? data.detail || data.message || data.error || "Failed to fetch ticket."
            : String(data || "Failed to fetch ticket.");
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
      const formattedResponse = formatTicketResponse(responseData);

      onSuccess(trimmed, formattedResponse, userMessage, requestConversationId);
      onClose();
    } catch (err) {
      if (err.status === 401) {
        handleLogout();
      } else if (err.status === 403) {
        setError(err.message || "Access denied to this ticket.");
      } else if (err.status === 404) {
        setError(err.message || "Ticket not found.");
      } else {
        setError(err.message || "Unable to fetch ticket details.");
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
            Status of Ticket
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
          Enter ticket number to view the details
        </p>

        <form onSubmit={handleSubmit} className="flex flex-col gap-4">
          <div>
            <label
              htmlFor="ticket-number-input"
              className="mb-1.5 block text-xs font-bold uppercase tracking-wide text-[var(--secondary-contrast)]"
            >
              Ticket Number <span className="text-[var(--danger-default)]">*</span>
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
              placeholder="e.g. INC0012345 or RITM0012345"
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
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting || !ticketNumber.trim()}
              className="rounded-xl bg-[var(--maroon-primary)] px-4 py-2 text-xs font-bold text-white hover:opacity-90 cursor-pointer disabled:cursor-not-allowed disabled:opacity-50"
            >
              {submitting ? "Fetching..." : "Submit"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}