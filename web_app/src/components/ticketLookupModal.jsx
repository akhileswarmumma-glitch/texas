import { useEffect, useRef, useState } from "react";
import { FiX } from "react-icons/fi";

export default function TicketLookupModal({ isOpen, onClose, onSuccess }) {
  const [ticketNumber, setTicketNumber] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const inputRef = useRef(null);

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

    setSubmitting(true);
    setError("");

    try {
      const response = await fetch("http://127.0.0.1:8000/get_ticket_by_number", {
        method: "POST", // Change to "GET" with query param if your backend expects GET
        headers: {
          "Content-Type": "application/json",
        },
        credentials: "include",
        body: JSON.stringify({ ticket_number: trimmed }),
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
        throw new Error(errMsg);
      }

      // Format whatever the API returns into a clean string/markdown for MessageBubble
      const formattedResponse =
        typeof data === "string"
          ? data
          : data.response ||
            data.message ||
            data.answer ||
            `\`\`\`json\n${JSON.stringify(data, null, 2)}\n\`\`\``;

      onSuccess(trimmed, formattedResponse);
      onClose();
    } catch (err) {
      setError(err.message || "Unable to fetch ticket details.");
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
            Get Ticket by Number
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

        <form onSubmit={handleSubmit} className="flex flex-col gap-4">
          <div>
            <label
              htmlFor="ticket-number-input"
              className="mb-1.5 block text-xs font-bold uppercase tracking-wide text-[var(--secondary-contrast)]"
            >
              Ticket Number
            </label>
            <input
              ref={inputRef}
              id="ticket-number-input"
              type="text"
              value={ticketNumber}
              disabled={submitting}
              onChange={(e) => setTicketNumber(e.target.value)}
              placeholder="e.g. INC0012345"
              className="w-full rounded-xl border border-emerald-800 bg-[#f6f1e6] px-3.5 py-2.5 text-sm text-[var(--secondary-contrast)] placeholder:text-[var(--text-muted)] focus:outline-none focus:ring-2 focus:ring-[var(--primary-default)]"
            />
            {error && (
              <p className="mt-1.5 text-xs font-semibold text-[var(--danger-default)]">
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