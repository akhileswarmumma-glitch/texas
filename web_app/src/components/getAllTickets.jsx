import { useState } from "react";
import { FiX } from "react-icons/fi";
import { useTranslation } from "react-i18next";
import { useUser } from "../context/UserContext.jsx";

export const formatAllTicketsResponse = (data, t) => {
  const nestedResponse = data?.response || data?.data;
  const response =
    nestedResponse && typeof nestedResponse === "object"
      ? nestedResponse
      : data;
  const agentMessage = [
    data?.agent_response,
    data?.agent_message,
    typeof data?.response === "string" ? data.response : "",
    data?.message,
    data?.answer,
    data?.text,
    response?.agent_response,
    response?.agent_message,
    typeof response?.response === "string" ? response.response : "",
    response?.message,
    response?.answer,
    response?.text,
  ].find((message) => typeof message === "string" && message.trim());
  const incidents = Array.isArray(response?.incidents) ? response.incidents : [];
  const requests = Array.isArray(response?.requests) ? response.requests : [];
  const lines = [agentMessage?.trim() || t("tickets.all_intro")];

  const appendGroup = (items, group, returnedCount, totalCount, truncated) => {
    lines.push(
      "",
      `### ${t(`tickets.all_groups.${group}`)} (${returnedCount ?? items.length}${
        totalCount !== undefined ? ` / ${totalCount}` : ""
      })`,
    );

    if (items.length === 0) {
      lines.push(t(`tickets.all_empty.${group}`));
      return;
    }

    for (const ticket of items) {
      lines.push(
        "",
        `- **${ticket.ticket_number || t("tickets.fields.unknown")}:** ${
          ticket.short_description || t("tickets.fields.no_description")
        }`,
        `  - **${t("tickets.fields.status")}:** ${ticket.status || t("tickets.fields.unknown")}`,
        `  - **${t("tickets.fields.created_at")}:** ${ticket.created_at || t("tickets.fields.unknown")}`,
      );
      if (ticket.stage) {
        lines.push(`  - **${t("tickets.fields.stage")}:** ${ticket.stage}`);
      }
      if (ticket.request_number) {
        lines.push(`  - **${t("tickets.fields.request_number")}:** ${ticket.request_number}`);
      }
      if (ticket.opened_by) {
        lines.push(`  - **${t("tickets.fields.opened_by")}:** ${ticket.opened_by}`);
      }
      if (ticket.requested_for) {
        lines.push(`  - **${t("tickets.fields.requested_for")}:** ${ticket.requested_for}`);
      }
    }

    if (truncated) {
      lines.push("", t("tickets.all_truncated", { count: totalCount ?? "" }));
    }
  };

  appendGroup(
    incidents,
    "incidents",
    response?.incidents_returned,
    response?.incidents_total_available,
    response?.incidents_truncated,
  );
  appendGroup(
    requests,
    "requests",
    response?.requests_returned,
    response?.requests_total_available,
    response?.requests_truncated,
  );

  return lines.join("\n");
};

export default function GetAllTicketsModal({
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
  const { handleLogout } = useUser();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  if (!isOpen) return null;

  const handleSubmit = async (event) => {
    event.preventDefault();
    setLoading(true);
    setError("");

    const userMessage = t("tickets.all_user_message");
    try {
      const requestConversationId =
        (await getConversationId?.()) || conversationId || "";
      const response = await fetch("http://127.0.0.1:8000/get_all_tickets", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({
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
            ? data.detail || data.message || data.error || t("tickets.all_failed")
            : String(data || t("tickets.all_failed"));
        const requestError = new Error(message);
        requestError.status = response.status;
        throw requestError;
      }

      onResponseMetadata?.(data);
      onSuccess(userMessage, formatAllTicketsResponse(data, t), requestConversationId);
      onClose();
    } catch (requestError) {
      if (requestError.status === 401) {
        await handleLogout?.();
      } else if (requestError.status === 403) {
        setError(t("tickets.access_denied_lookup"));
      } else {
        setError(requestError.message || t("tickets.all_unavailable"));
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 px-4 backdrop-blur-[1px]"
      onClick={loading ? undefined : onClose}
    >
      <div
        className="w-full max-w-md rounded-2xl border border-emerald-900/20 bg-[#faf5ea] p-6 text-[var(--secondary-contrast)] shadow-2xl"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="mb-4 flex items-center justify-between">
          <h3 className="text-lg font-extrabold text-[var(--maroon-primary)]">
            {t("tickets.all_title")}
          </h3>
          <button
            type="button"
            onClick={onClose}
            disabled={loading}
            aria-label={t("tickets.close")}
            className="cursor-pointer rounded-full p-1 text-gray-500 hover:bg-black/5 hover:text-gray-800 disabled:opacity-50"
          >
            <FiX size={18} />
          </button>
        </div>
        <p className="-mt-2 mb-4 text-sm text-[var(--text-muted)]">
          {t("tickets.all_description")}
        </p>
        {error && (
          <p className="mb-3 text-xs font-semibold text-[var(--danger-default)]" role="alert">
            {error}
          </p>
        )}
        <form onSubmit={handleSubmit} className="flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            disabled={loading}
            className="cursor-pointer rounded-xl border border-gray-300 bg-white px-4 py-2 text-xs font-bold text-gray-700 hover:bg-gray-100 disabled:opacity-50"
          >
            {t("tickets.cancel")}
          </button>
          <button
            type="submit"
            disabled={loading}
            className="cursor-pointer rounded-xl bg-[var(--maroon-primary)] px-4 py-2 text-xs font-bold text-white hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {loading ? t("tickets.all_fetching") : t("tickets.all_action")}
          </button>
        </form>
      </div>
    </div>
  );
}
