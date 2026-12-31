import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { FaUser } from "react-icons/fa";
import {
  FiLogOut,
  FiPlus,
  FiMic,
  FiSquare,
  FiChevronDown,
  FiMessageSquare,
  FiPlay,
  FiPause,
  FiRotateCcw,
  FiLink,
  FiCheckCircle,
  FiPower,
  FiArrowUp,
  FiCopy,
  FiCheck,
  FiX,
  FiSearch,
  FiEdit3,
  FiTag,
} from "react-icons/fi";
import ReactMarkdown from "react-markdown";
import "./markdown.css";
import remarkGfm from "remark-gfm";
import { Dropdown } from "./dropDown.jsx";
import useTextAgent from "./aiTextResponse.jsx";
import useVoiceAgent from "./aiVoiceResponse.jsx";
import WarningPopUp from "./warningPopUp.jsx";
import ChatConsentFlow from "./chatConsentFlow.jsx";
import texasLogo from "../assets/texas-logo.png";
import robotLogo from "../assets/robot-logo.png";
import TicketLookupModal from "./getTicketByNumber.jsx"
import UpdateTicketModal from "./updateTicket.jsx";
import { formatAllTicketsResponse } from "./getAllTickets.jsx";
import { useTranslation } from "react-i18next";
import { useUser } from "../context/UserContext.jsx";

function formatDuration(t) {
  if (!t && t !== 0) return "0:00";
  const sec = Math.floor(t || 0);
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${m}:${s.toString().padStart(2, "0")}`;
}

function CurrentResponsePlayer({
  audioCurrentTime,
  audioDuration,
  isPlaying,
  stateLabel,
  onSeek,
  onReplay,
}) {
  const { t } = useTranslation();
  const barRef = useRef(null);
  const progress = audioDuration
    ? Math.min(1, audioCurrentTime / audioDuration)
    : 0;

  const handleBarClick = (ev) => {
    const bar = barRef.current;
    if (!bar || !audioDuration) return;
    const rect = bar.getBoundingClientRect();
    const rel = Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width));
    onSeek?.(rel * audioDuration);
  };

  return (
    <>
      <div className="flex flex-row items-center gap-3">
        <AgentAvatar />
        <div
          className="rounded-xl border w-full px-4 py-3"
          style={{ borderColor: "#2a2f3a" }}
        >
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={onReplay}
              aria-label={t("chat.actions.replay_from_start")}
              className="flex-shrink-0 w-8 h-8 cursor-pointer rounded-full grid place-items-center border"
              style={{
                background: "var(--primary-bg)",
                color: "var(--secondary-contrast)",
              }}
            >
              <FiRotateCcw size={13} />
            </button>
            <span
              className="text-[10px] w-8 flex-shrink-0"
              style={{ color: "var(--secondary-contrast)" }}
            >
              {formatDuration(audioCurrentTime)}
            </span>
            <div
              ref={barRef}
              onClick={handleBarClick}
              className="relative flex-1 h-[5px] rounded-full cursor-pointer"
              style={{ background: "#2d3240" }}
            >
              <div
                className="absolute left-0 top-0 bottom-0 rounded-full"
                style={{
                  width: `${progress * 100}%`,
                  background: "linear-gradient(90deg,#5b8cff,#7c5cff)",
                }}
              />
              <div
                className="absolute top-1/2 w-[11px] h-[11px] rounded-full bg-white shadow"
                style={{
                  left: `${progress * 100}%`,
                  transform: "translate(-50%, -50%)",
                }}
              />
            </div>
            <span
              className="text-[10px] w-8 flex-shrink-0 text-right"
              style={{ color: "var(--secondary-contrast)" }}
            >
              {formatDuration(audioDuration)}
            </span>
          </div>
        </div>
      </div>
    </>
  );
}

// const QUICK_INQUIRIES = [
//   {
//     category: "HR & Benefits",
//     text: "How do I enroll in or update my benefits?",
//   },
//   {
//     category: "HR & Payroll",
//     text: "How do I update my W-4 or tax withholding forms?",
//   },
//   {
//     category: "POS & Billing",
//     text: "How do I replace or redeem a damaged gift card?",
//   },
//   {
//     category: "Finance & Ops",
//     text: "How do I contact travel, expense or vendor support?",
//   },
//   {
//     text: "How to access my W2?",
//   },
//   {
//     text: "How to access my paystub?",
//   },
// ];

// const QUICK_INQUIRIES = {
//   en: [
//     {
//       category: "HR & Benefits",
//       text: "How do I enroll in or update my benefits?",
//     },
//     {
//       category: "HR & Payroll",
//       text: "How do I update my W-4 or tax withholding forms?",
//     },
//     {
//       category: "POS & Billing",
//       text: "How do I replace or redeem a damaged gift card?",
//     },
//     {
//       category: "Finance & Ops",
//       text: "How do I contact travel, expense or vendor support?",
//     },
//     {
//       text: "How to access my W2?",
//     },
//     {
//       text: "How to access my paystub?",
//     },
//   ],
//   es: [
//     {
//       category: "RR. HH. y Beneficios",
//       text: "¿Cómo me inscribo o actualizo mis beneficios?",
//     },
//     {
//       category: "RR. HH. y Nómina",
//       text: "¿Cómo actualizo mi formulario W-4 o mis retenciones de impuestos?",
//     },
//     {
//       category: "POS y Facturación",
//       text: "¿Cómo reemplazo o canjeo una tarjeta de regalo dañada?",
//     },
//     {
//       category: "Finanzas y Operaciones",
//       text: "¿Cómo contacto al soporte de viajes, gastos o proveedores?",
//     },
//     {
//       text: "¿Cómo accedo a mi formulario W-2?",
//     },
//     {
//       text: "¿Cómo accedo a mi recibo de pago?",
//     },
//   ],
// };

function AgentAvatar() {
  return (
    <div className="w-8 h-8 flex-none rounded-full bg-[var(--maroon-primary)] text-black grid place-items-center text-lg font-extrabold">
      <img src={robotLogo} alt="Roadie Ranger" className="block h-full w-full rounded-full object-cover" />
    </div>
  );
}
const markdownRendor = {
  a: ({ node, href, children, ...props }) => {
    const { index, siblingCount, ordinal, isHeader, ...restHtmlProps } = props;

    return (
      <a
        {...restHtmlProps}
        href={href}
        target="_blank"
        rel="noopener noreferrer"
        onClick={(e) => e.stopPropagation()}
      >
        {children}
      </a>
    );
  },
};

const MessageBubble = memo(function MessageBubble({ item, mode, onAction, onConsentComplete, disabled = false, isLastAgentMessage = false }) {
  const { t, i18n } = useTranslation()
  const responseLanguage = item.response_language === "es" ? "es" : "en";
  // const actionT = i18n.getFixedT(responseLanguage);

  const [showResources, setShowResources] = useState(false);
  const [showConsent, setShowConsent] = useState(true);
  const [copied, setCopied] = useState(false);
  const contentRef = useRef(null);

  const resources = item.resources || [];
  const hasMissingTools = Array.isArray(item.missingTools) && item.missingTools.length > 0;
  const needsConsent = hasMissingTools && (Boolean(item.link) || Boolean(item.consentRequired));
  const isAgent = item.sender !== "user";

  const isCacheHit =
    (item.cache_hit || item.cacheHit || "").toString().toLowerCase() === "hit";

  const normalizedMessage = String(item.message || "")
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-z0-9\s]/g, " ")
    .replace(/\s+/g, " ")
    .trim();

  const isSatisfactionPrompt =
    normalizedMessage.includes("are you satisfied with the response") ||
    normalizedMessage.includes("are you satisfied") ||
    normalizedMessage.includes("estas satisfecho con la respuesta") ||
    normalizedMessage.includes("esta satisfecho con la respuesta");

  const englishPrompt =
    normalizedMessage.includes("are you satisfied with the response") ||
    normalizedMessage.includes("are you satisfied");

  const spanishPrompt =
    normalizedMessage.includes("estas satisfecho con la respuesta") ||
    normalizedMessage.includes("esta satisfecho con la respuesta");

  // "en" for the English prompt, "es" for the Spanish prompt,
  // otherwise fall back to the currently selected UI language
  const promptLanguage = englishPrompt
    ? "en"
    : spanishPrompt
      ? "es"
      : responseLanguage

  const actionT = i18n.getFixedT(promptLanguage);

  const handleCopy = useCallback(async () => {
    const container = contentRef.current;
    if (!container && !item.message) return;

    const htmlContent = container ? container.innerHTML : item.message;
    // innerText preserves visual table tabs/newlines and list structure better than raw markdown
    const plainText = container?.innerText?.trim() || item.message || "";

    try {
      if (navigator.clipboard && window.ClipboardItem) {
        const htmlBlob = new Blob([htmlContent], { type: "text/html" });
        const textBlob = new Blob([plainText], { type: "text/plain" });

        await navigator.clipboard.write([
          new ClipboardItem({
            "text/html": htmlBlob,
            "text/plain": textBlob,
          }),
        ]);
      } else {
        await navigator.clipboard.writeText(plainText);
      }

      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch (err) {
      // Fallback for older browsers or non-HTTPS contexts
      try {
        const range = document.createRange();
        if (container) {
          range.selectNodeContents(container);
          const selection = window.getSelection();
          selection?.removeAllRanges();
          selection?.addRange(range);
          document.execCommand("copy");
          selection?.removeAllRanges();
          setCopied(true);
          setTimeout(() => setCopied(false), 2000);
        }
      } catch (fallbackErr) {
        console.error("Failed to copy agent response:", fallbackErr);
      }
    }
  }, [item.message]);

  return (
    <div
      className={`flex gap-3 items-start ${item.sender === "user" ? "justify-end" : ""}`}
    >
      <div
        className={`max-w-[90%] p-3.5 rounded-xl text-sm break-words ${item.sender === "user" ? "bg-[var(--success-contrast)] border border-[var(--primary-bg)] text-[var(--secondary-contrast)] rounded-br-[4px]" : "bg-[#F2E8D2] border-l-2 border-[var(--maroon-primary)] text-[var(--secondary-contrast)] rounded-bl-[4px]"}`}
      >
        {isAgent && (
          <div className="flex items-center justify-between gap-4 mb-1">
            <div className="text-[var(--maroon-primary)] text-xs font-extrabold">
              ✦ Roadie Ranger
            </div>

            {!item.streaming && item.message && (
              <button
                type="button"
                onClick={handleCopy}
                title={copied ? t("chat.copied") : t("chat.accessibility.copy_response")}
                aria-label={copied ? t("chat.accessibility.response_copied") : t("chat.accessibility.copy_response")}
                className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-semibold text-[var(--maroon-primary)] hover:bg-black/5 transition-colors cursor-pointer"
              >
                {copied ? (
                  <>
                    <FiCheck className="text-xs text-[var(--success-default)]" />
                    <span>{t("chat.copied")}</span>
                  </>
                ) : (
                  <>
                    <FiCopy className="text-xs" />
                    <span>{t("chat.copy")}</span>
                  </>
                )}
              </button>
            )}
          </div>
        )}

        <div ref={contentRef} className="chat-markdown">
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            components={markdownRendor}
          >
            {item.message}
          </ReactMarkdown>
        </div>

        {resources.length > 0 && (
          <div className="border-t border-emerald-900 mt-3 pt-2">
            <button
              type="button"
              onClick={() => setShowResources((value) => !value)}
              className="w-full flex items-center justify-between text-yellow-400 text-xs font-extrabold"
            >
              <span>🔗 {resources.length} Sources Used</span>
              <FiChevronDown
                className={showResources ? "transform rotate-180" : ""}
              />
            </button>
            {showResources && (
              <div className="flex flex-col gap-2 mt-2">
                {resources.map((resource, index) => (
                  <a
                    key={`${resource.url}-${index}`}
                    href={resource.url}
                    target="_blank"
                    rel="noreferrer"
                    className="flex gap-2 items-center bg-[#08281d] border border-emerald-800 rounded-lg p-2 text-sm text-gray-200 no-underline"
                  >
                    📄 <span>{resource.name || resource.url}</span>
                  </a>
                ))}
              </div>
            )}
          </div>
        )}

        {needsConsent && showConsent && (
          <ChatConsentFlow
            missingTools={item.missingTools || []}
            initialLink={item.link || ""}
            subtitleKey={mode === "voice"
              ? "consent.voice_in_chat_consent_card_sub_title"
              : "consent.in_chat_consent_card_sub_title"}
            subtitleLanguage={mode === "voice" ? item.response_language : undefined}
            onComplete={() => {
              onConsentComplete?.();
            }}
          />
        )}
        {isAgent && !item.streaming && isLastAgentMessage && (englishPrompt || spanishPrompt) && (
          <div className={`flex flex-wrap gap-2 mt-3 pt-2 border-t border-black/10 ${mode === "voice" ? "italic cursor-not-allowed" : ""}`}>
            <button
              type="button"
              disabled={disabled || mode === "voice"}
              onClick={() => onAction?.(actionT("chat.yes_action"), isCacheHit)}
              className={`rounded-lg text-[var(--success-default)] bg-white px-3 py-1.5 text-xs font-bold hover:opacity-90 disabled:opacity-50 ${mode === "voice" ? "cursor-not-allowed opacity-50" : "cursor-pointer"}`}
            >
              {mode === "voice" ? `“${actionT("chat.yes")}”` : actionT("chat.yes")}
            </button>
            <button
              type="button"
              disabled={disabled || mode === "voice"}
              onClick={() => onAction?.(actionT("chat.no_action"), isCacheHit)}
              className={`rounded-lg text-[var(--danger-default)] bg-white px-3 py-1.5 text-xs font-bold hover:opacity-90 disabled:opacity-50 ${mode === "voice" ? "cursor-not-allowed opacity-50" : "cursor-pointer"}`}
            >
              {mode === "voice" ? `“${actionT("chat.no")}”` : actionT("chat.no")}
            </button>
            {/* <button
              type="button"
              disabled={disabled || mode === "voice"}
              onClick={() =>
                onAction?.(actionT("chat.summarize_action"))
              }
              className="rounded-lg bg-[var(--maroon-primary)] text-white px-3 py-1.5 text-xs font-bold cursor-pointer hover:opacity-90 disabled:opacity-50"
            >
              {actionT("chat.summarize")}
            </button> */}
          </div>
        )}
      </div>
    </div>
  );
});

function TypingIndicator({ label }) {
  const { t } = useTranslation();
  return (
    <div className="flex gap-3 items-start">
      <AgentAvatar />
      <div className="max-w-[80%] p-3.5 rounded-xl text-sm break-words bg-[#F2E8D2] border-l-2 border-[var(--maroon-primary)] text-gray-200">
        <div className="text-[var(--maroon-primary)] text-xs font-extrabold mb-1">
          ✦ Roadie Ranger
        </div>
        {label && (
          <div
            className="mb-2 flex items-center gap-2 text-sm text-[var(--secondary-contrast)]"
            role="status"
            aria-live="polite"
          >
            <span className="relative flex h-2.5 w-2.5 shrink-0" aria-hidden="true">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[var(--tertiary-default)] opacity-70" />
              <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-[var(--maroon-primary)]" />
            </span>
            <span className="text-[var(--primary-default)]">{label}</span>
            {/* <span className="ml-1 inline-flex items-center gap-1" aria-hidden="true">
              <span className="h-1.5 w-1.5 rounded-full bg-[var(--primary-default)] animate-[thinking_1s_ease-in-out_infinite]" />
              <span className="h-1.5 w-1.5 rounded-full bg-[var(--primary-light)] animate-[thinking_1s_ease-in-out_0.2s_infinite]" />
              <span className="h-1.5 w-1.5 rounded-full bg-[var(--tertiary-default)] animate-[thinking_1s_ease-in-out_0.4s_infinite]" />
            </span> */}
          </div>
        )}
        {/* <div className="flex gap-1"><span className="w-2 h-2 bg-[var(--primary-lighter)] rounded-full animate-pulse" /><span className="w-2 h-2 bg-[var(--primary-light)] rounded-full animate-pulse delay-75" /><span className="w-2 h-2 bg-[var(--primary-default)] rounded-full animate-pulse delay-150" /></div> */}
        <div
          className="flex items-center gap-1 h-6"
          aria-hidden="true"
        >
          <span
            className="
              w-1.5 h-2 rounded-full
              bg-[var(--primary-lighter)]
              animate-[thinking_1s_ease-in-out_infinite]
            "
          />

          <span
            className="
              w-1.5 h-4 rounded-full
              bg-[var(--primary-light)]
              animate-[thinking_1s_ease-in-out_0.15s_infinite]
            "
          />

          <span
            className="
              w-1.5 h-5 rounded-full
              bg-[var(--primary-default)]
              animate-[thinking_1s_ease-in-out_0.3s_infinite]
            "
          />

          <span
            className="
              w-1.5 h-4 rounded-full
              bg-[var(--primary-light)]
              animate-[thinking_1s_ease-in-out_0.45s_infinite]
            "
          />

          <span
            className="
              w-1.5 h-2 rounded-full
              bg-[var(--primary-lighter)]
              animate-[thinking_1s_ease-in-out_0.6s_infinite]
            "
          />

          <span className="sr-only">{t("chat.thinking")}</span>
        </div>
      </div>
    </div>
  );
}

function ChatExperience({
  firstName,
  userInfo,
  userEmail,
  initials,
  sessionId,
  onNewChat,
  onLogout,
}) {
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState("");
  const [mode, setMode] = useState(null); // null = choose mode on landing, 'text' or 'voice'
  const [showModeWarning, setShowModeWarning] = useState(false);
  const [pendingMode, setPendingMode] = useState(null);
  const [showDisconnectWarning, setShowDisconnectWarning] = useState(false);
  const [voiceNotice, setVoiceNotice] = useState("");
  const textareaRef = useRef(null);
  const [loading, setLoading] = useState(false);
  const [showProfile, setShowProfile] = useState(false);
  const [sessionIdCopied, setSessionIdCopied] = useState(false);
  const { t, i18n } = useTranslation();
  const selectedLanguage = i18n.resolvedLanguage || "en";
  const messagesEndRef = useRef(null);
  const profileRef = useRef(null);
  const wasVoiceActive = useRef(false);
  const skipVoiceCloseRefresh = useRef(false);
  const pendingQueryRef = useRef("");
  const pendingVoiceStartRef = useRef(false);
  const [consentPending, setConsentPending] = useState(false);

  const addMessage = useCallback((message, sender = "ai", meta = {}) => {
    const streaming = Boolean(meta.streaming);
    if (sender === "user" && meta.voice_input) {
      pendingQueryRef.current = String(message || "").trim();
    }
    if (sender === "ai" && !streaming) {
      const hasMissingTools =
        Array.isArray(meta.missingTools) && meta.missingTools.length > 0;
      const needsConsent = Boolean(meta.consentRequired) && hasMissingTools;
      setConsentPending(needsConsent);
      if (!needsConsent) {
        pendingQueryRef.current = "";
      }
    }

    setMessages((previous) => {
      if (sender === "ai" && streaming) {
        const index = [...previous]
          .map((item, i) => ({ item, i }))
          .reverse()
          .find(({ item }) => item.sender === "ai" && item.streaming)?.i;
        if (index !== undefined) {
          return previous.map((item, i) =>
            i === index ? { ...item, message: item.message + message } : item,
          );
        }
        return [
          ...previous,
          {
            id: `${Date.now()}-ai`,
            sender: "ai",
            message,
            streaming: true,
            ...meta,
          },
        ];
      }

      if (sender === "ai") {
        const index = [...previous]
          .map((item, i) => ({ item, i }))
          .reverse()
          .find(({ item }) => item.sender === "ai" && item.streaming)?.i;

        if (index !== undefined) {
          return previous.map((item, i) =>
            i === index
              ? {
                ...item,
                message,
                streaming: false,
                message_id: meta.message_id || item.message_id,
                link: meta.link || item.link,
                resources: meta.resources || item.resources,
                consentRequired: meta.consentRequired,
                missingTools: meta.missingTools || item.missingTools,
                cache_hit: meta.cache_hit || meta.cacheHit || item.cache_hit || item.cacheHit,
                response_language: meta.response_language || item.response_language,
              }
              : item,
          );
        }
      }

      return [
        ...previous,
        {
          id: `${Date.now()}-${Math.random()}`,
          sender,
          message,
          streaming: false,
          ...meta,
        },
      ];
    });
  }, []);

  const [showTicketModal, setShowTicketModal] = useState(false);
  const [showUpdateTicketModal, setShowUpdateTicketModal] = useState(false);
  const handleTicketSuccess = useCallback(
    async (ticketNumber, agentResponse, userMessage) => {
      if (mode === null) {
        setMode("text");
      }
      addMessage(
        userMessage || t("tickets.lookup_user_message", { ticketNumber }),
        "user",
      );
      addMessage(agentResponse, "ai");
    },
    [addMessage, mode, t],
  );

  const handleUpdateTicketSuccess = useCallback(
    async (ticketNumber, comments, confirmation, userMessage) => {
      if (mode === null) {
        setMode("text");
      }
      addMessage(
        userMessage ||
          t("tickets.update_user_message", { ticketNumber, comments }),
        "user",
      );
      addMessage(confirmation, "ai");
    },
    [addMessage, mode, t],
  );

  const removeMessageById = useCallback((messageId) => {
    setMessages((previous) =>
      previous.filter((item) => item.message_id !== messageId),
    );
  }, []);

  const handleLogout = useCallback(async () => {
    await onLogout();
  }, [onLogout]);

  /*
  const checkVoiceConsent = useCallback(async () => {
    const apiBase = (import.meta.env.VITE_API_BASE || "").replace(/\/+$/, "");
    const consentApi = apiBase
      ? `${apiBase}/api/consent/verify`
      : "/api/consent/verify";

    const toolsToCheck = [
      { toolId: "snow", toolName: "Snow-Check-Consent" },
      { toolId: "ai-search", toolName: "AI-Search-Check-Consent" },
    ];

    const missingTools = [];
    let initialLink = "";

    for (let i = 0; i < toolsToCheck.length; i++) {
      const tool = toolsToCheck[i];
      const response = await fetch(consentApi, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Accept-Language": selectedLanguage,
        },
        credentials: "include",
        body: JSON.stringify({
          tool: tool.toolId,
          agent_name: tool.toolName,
        }),
      });

      if (response.status === 401) {
        await handleLogout();
        return { unauthorized: true, missingTools: [], initialLink: "" };
      }

      if (!response.ok) {
        throw new Error(`Consent check failed: ${response.status}`);
      }

      const data = await response.json();
      if (data.consent_required) {
        // Stop immediately on the first tool needing consent and pass it + remaining tools to ChatConsentFlow
        const remainingToolIds = toolsToCheck.slice(i).map((tItem) => tItem.toolId);
        return {
          unauthorized: false,
          missingTools: remainingToolIds,
          initialLink: data.consent_link || "",
        };
      }
    }

    return { unauthorized: false, missingTools, initialLink };
  }, [handleLogout, selectedLanguage]);
  */

  const {
    sendMessage: sendTextMessage,
    sendButtonAction,
    getConversationId: getTextConversationId,
    getInteractionId: getTextInteractionId,
    getPreviousResponseId: getTextPreviousResponseId,
    updateConversationContext: updateTextConversationContext,
    progressLabel: textProgressLabel,
    stop: stopTextStream,
  } = useTextAgent(
    addMessage,
    setLoading,
    handleLogout,
    sessionId,
    selectedLanguage,
  );

  const ticketConversationCreationRef = useRef(null);
  const getTicketConversationId = useCallback(async () => {
    const currentConversationId = getTextConversationId() || sessionId;
    if (currentConversationId) return currentConversationId;

    // Share an in-flight creation request so concurrent ticket actions cannot
    // mint multiple conversation IDs.
    if (ticketConversationCreationRef.current) {
      return ticketConversationCreationRef.current;
    }

    const creationRequest = (async () => {
      const createdConversationId = await onNewChat();
      if (createdConversationId) {
        // Immediately seed the text hook as well as the parent session state;
        // the hook can then reuse this ID without requesting another one.
        updateTextConversationContext({
          conversation_id: createdConversationId,
        });
        return createdConversationId;
      }
      throw new Error(t("chat.error_start"));
    })();

    ticketConversationCreationRef.current = creationRequest;
    try {
      return await creationRequest;
    } finally {
      if (ticketConversationCreationRef.current === creationRequest) {
        ticketConversationCreationRef.current = null;
      }
    }
  }, [getTextConversationId, onNewChat, sessionId, t, updateTextConversationContext]);

  const audioRef = useRef(null);
  const suppressPauseNotifyRef = useRef(false);
  const playbackEndedNotifiedRef = useRef(false);
  const setAgentSpeakingGateRef = useRef(null);
  const [agentSpeaking, setAgentSpeaking] = useState(false);
  const [audioCurrentTime, setAudioCurrentTime] = useState(0);
  const [audioDuration, setAudioDuration] = useState(0);
  const [audioBlob, setAudioBlob] = useState(null);
  const [audioUrl, setAudioUrl] = useState(null);
  const [isPlaying, setIsPlaying] = useState(false);

  const formatTime = (t) => {
    if (!t && t !== 0) return "0:00";
    const sec = Math.floor(t || 0);
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return `${m}:${s.toString().padStart(2, "0")}`;
  };

  const handleAudio = useCallback(({ url, blob, format }) => {
    try {
      if (!audioRef.current) return;
      // programmatic swap: mark suppress so pause handler doesn't notify
      if (!audioRef.current.paused) {
        suppressPauseNotifyRef.current = true;
        audioRef.current.pause();
      }
      audioRef.current.src = url;
      setAudioUrl(url);
      setAudioBlob(blob || null);
      setIsPlaying(false);
      playbackEndedNotifiedRef.current = false;
      setAgentSpeaking(true);
      // attempt to play and notify server via hook when started (hook returns notifier)
      const playPromise = audioRef.current.play();
      if (playPromise && typeof playPromise.then === "function") {
        playPromise.catch((err) => {
          console.warn("Autoplay blocked or failed:", err);
        });
      }
    } catch (err) {
      console.error("handleAudio error", err);
    }
  }, []);

  const handleInterrupt = useCallback(() => {
    const audio = audioRef.current;
    if (audio) {
      const currentTime = Number.isFinite(audio.currentTime)
        ? audio.currentTime
        : 0;

      // Mute FIRST — this silences the output path within a few ms,
      // unlike pause() alone which can leave 1-2s of buffered audio playing.
      suppressPauseNotifyRef.current = true;
      audio.muted = true;
      if (!audio.paused) {
        audio.pause();
      }
      audio.currentTime = currentTime;
      audio.muted = false; // restore so future playback isn't silent
    }
    setIsPlaying(false);
    setAgentSpeaking(false);
    setAgentSpeakingGateRef.current?.(false); // read via ref — avoids TDZ
    setLoading(false);
  }, []); // no dependency on setAgentSpeakingGate — breaks the circular/TDZ issue

  const handleReplay = useCallback(() => {
    if (!audioRef.current) return;
    audioRef.current.currentTime = 0;
    setAudioCurrentTime(0);
    const p = audioRef.current.play();
    if (p && p.then) p.catch(() => { });
  }, []);

  const {
    isVoiceActive,
    setIsVoiceActive,
    startVoiceSession,
    stopVoiceSession,
    startCapture,
    stopCapture,
    suspendCapture,
    micLevel,
    status: voiceStatus,
    progressLabel: voiceProgressLabel,
    speakingPaused,
    pauseSpeaking,
    resumeSpeaking,
    notifyPlaybackStarted,
    notifyPlaybackEnded,
    setAgentSpeakingGate,
    sendTextInput: sendVoiceTextInput,
  } = useVoiceAgent(
    addMessage,
    setLoading,
    {
      onAudio: handleAudio,
      onInterrupt: handleInterrupt,
      onNotice: setVoiceNotice,
      onRemoveMessage: removeMessageById,
    },
    sessionId,
    selectedLanguage,
  );

  const handleGetAllTickets = useCallback(async () => {
    if (loading || isVoiceActive) return;
    const API_BASE = (import.meta.env.VITE_API_BASE || "").replace(/\/+$/, "");
    const TICKET_API = API_BASE
    ? `${API_BASE}/ticket/get_all_incidents`
    : "/ticket/get_all_incidents";

    // const TICKET_API = "http://127.0.0.1:8000/get_all_tickets"

    setLoading(true);
    const userMessage = t("tickets.all_user_message");
    try {
      const requestConversationId = await getTicketConversationId();
      const response = await fetch(TICKET_API, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({
          user_message: userMessage,
          conversation_id: requestConversationId,
          interaction_id: getTextInteractionId() || "",
          previous_response_id: getTextPreviousResponseId() || "",
        }),
      });

      const contentType = response.headers.get("content-type") || "";
      const data = contentType.includes("application/json")
        ? await response.json()
        : await response.text();

      if (!response.ok) {
        if (response.status === 401) {
          await handleLogout();
          return;
        }
        const message =
          typeof data === "object" && data !== null
            ? data.detail || data.message || data.error || t("tickets.all_failed")
            : String(data || t("tickets.all_failed"));
        throw new Error(
          response.status === 403 ? t("tickets.access_denied_lookup") : message,
        );
      }

      updateTextConversationContext(data);
      if (mode === null) setMode("text");
      addMessage(userMessage, "user");
      addMessage(formatAllTicketsResponse(data, t), "ai");
    } catch (requestError) {
      addMessage(requestError.message || t("tickets.all_unavailable"), "ai", {
        error: true,
      });
    } finally {
      setLoading(false);
    }
  }, [
    addMessage,
    getTextInteractionId,
    getTextPreviousResponseId,
    getTicketConversationId,
    handleLogout,
    isVoiceActive,
    loading,
    mode,
    t,
    updateTextConversationContext,
  ]);

  const startVoiceChat = useCallback(async () => {
    // setLoading(true);
    try {
      /*
      // Consent pre-check is intentionally skipped for voice mode.
      const { unauthorized, missingTools, initialLink } =
        await checkVoiceConsent();

      if (unauthorized) {
        setLoading(false);
        return;
      }

      if (missingTools.length > 0) {
        pendingVoiceStartRef.current = true;
        setLoading(false);
        addMessage(
          t("consent.voice_required_message", {
            defaultValue:
              "",
          }),
          "ai",
          {
            consentRequired: true,
            missingTools,
            link: initialLink,
          },
        );
        return;
      }

      pendingVoiceStartRef.current = false;
      setLoading(false);
      */

      const nextSessionId = await onNewChat();
      await startVoiceSession({ sessionId: nextSessionId || sessionId });
    } catch (error) {
      console.error("Failed to start voice chat:", error);
      setLoading(false);
      addMessage(t("chat.error_start"), "ai", { error: true });
    }
  }, [
    addMessage,
    onNewChat,
    sessionId,
    startVoiceSession,
    t,
  ]);

  const handleConsentCompleted = useCallback(async () => {
    setConsentPending(false);

    if (mode === "voice") {
      pendingVoiceStartRef.current = false;
      const queryToRetry = pendingQueryRef.current?.trim();
      if (queryToRetry && sendVoiceTextInput(queryToRetry)) {
        setLoading(true);
      }
      return;
    }

    if (pendingVoiceStartRef.current) {
      pendingVoiceStartRef.current = false;
      const nextSessionId = await onNewChat();
      await startVoiceSession({ sessionId: nextSessionId || sessionId });
      return;
    }

    const queryToRetry = pendingQueryRef.current?.trim();
    if (!queryToRetry || loading) return;

    addMessage(queryToRetry, "user");
    void sendTextMessage(queryToRetry, sessionId, { reSubmit: true });
  }, [
    addMessage,
    loading,
    mode,
    onNewChat,
    sendTextMessage,
    sendVoiceTextInput,
    sessionId,
    startVoiceSession,
  ]);

  const handleSatisfactionAction = useCallback(async (text) => {
    if (loading || isVoiceActive) return;

    const action = text.trim();
    if (!action) return;

    addMessage(action, "user");
    setLoading(true);
    try {
      await sendButtonAction(action);
    } catch (error) {
      console.error("Failed to submit satisfaction action:", error);
      addMessage(
        "Unable to submit your feedback. Please try again.",
        "ai",
        { error: true },
      );
    } finally {
      setLoading(false);
    }
  }, [addMessage, isVoiceActive, loading, sendButtonAction]);

  const handlePlaybackToggle = useCallback(() => {
    const audio = audioRef.current;
    if (!audio) return;

    if (audio.paused) {
      const playPromise = audio.play();
      if (playPromise?.then) playPromise.catch(() => { });
      return;
    }

    const currentTime = Number.isFinite(audio.currentTime) ? audio.currentTime : 0;
    audio.muted = true;
    pauseSpeaking?.();
    audio.pause();
    audio.currentTime = currentTime;
    audio.muted = false;

    playbackEndedNotifiedRef.current = true;
    setIsPlaying(false);
    setAgentSpeaking(false);
    setAgentSpeakingGate?.(false);
    notifyPlaybackEnded();
  }, [notifyPlaybackEnded, pauseSpeaking, setAgentSpeakingGate]);



  useEffect(() => {
    setAgentSpeakingGateRef.current = setAgentSpeakingGate;
  }, [setAgentSpeakingGate]);

  const [isRecording, setIsRecording] = useState(false);
  const [pttMode, setPttMode] = useState(true);
  const pttHeldRef = useRef(false);

  const beginPttCapture = useCallback(async () => {
    if (!isVoiceActive || !pttMode || loading || consentPending || pttHeldRef.current) {
      return;
    }

    pttHeldRef.current = true;
    try {
      suspendCapture();
      setIsRecording(true);

      if (agentSpeaking || isPlaying) {
        handleInterrupt();
        await new Promise((resolve) => setTimeout(resolve, 1000));
        if (!pttHeldRef.current) return;
      }

      await startCapture();
    } catch (err) {
      console.error(err);
      pttHeldRef.current = false;
      setIsRecording(false);
    }
  }, [
    isVoiceActive,
    pttMode,
    loading,
    consentPending,
    agentSpeaking,
    isPlaying,
    handleInterrupt,
    suspendCapture,
    startCapture,
  ]);

  const endPttCapture = useCallback(() => {
    if (!pttHeldRef.current) return;
    pttHeldRef.current = false;

    try {
      stopCapture();
    } catch (err) {
      console.error(err);
    }
    setIsRecording(false);
  }, [stopCapture]);

  const resetMicForNewVoiceSession = useCallback(() => {
    pttHeldRef.current = false;
    setConsentPending(false);
    setIsRecording(false);
    try {
      stopCapture();
    } catch (err) {
      console.warn("Failed to reset microphone for new voice session:", err);
    }
  }, [stopCapture]);

  useEffect(() => {
    if (mode !== "voice" || !isVoiceActive || !pttMode) return;

    const isEditableTarget = (target) => {
      if (!(target instanceof HTMLElement)) return false;
      const tag = target.tagName;
      return (
        tag === "INPUT" ||
        tag === "TEXTAREA" ||
        tag === "SELECT" ||
        target.isContentEditable
      );
    };

    const handleKeyDown = (event) => {
      if (event.code !== "Space") return;
      if (isEditableTarget(event.target)) return;
      if (showModeWarning || showDisconnectWarning || Boolean(voiceNotice)) return;

      event.preventDefault();
      if (event.repeat) return;

      void beginPttCapture();
    };

    const handleKeyUp = (event) => {
      if (event.code !== "Space") return;
      if (isEditableTarget(event.target)) return;

      event.preventDefault();
      endPttCapture();
    };

    const handleWindowBlur = () => {
      endPttCapture();
    };

    window.addEventListener("keydown", handleKeyDown);
    window.addEventListener("keyup", handleKeyUp);
    window.addEventListener("blur", handleWindowBlur);

    return () => {
      window.removeEventListener("keydown", handleKeyDown);
      window.removeEventListener("keyup", handleKeyUp);
      window.removeEventListener("blur", handleWindowBlur);
    };
  }, [
    mode,
    isVoiceActive,
    pttMode,
    showModeWarning,
    showDisconnectWarning,
    voiceNotice,
    beginPttCapture,
    endPttCapture,
  ]);

  const listeningBlocked = loading || agentSpeaking || isPlaying;
  const listeningStatusText = loading
    ? t("voice.listening_paused")
    : pttMode
      ? t("voice.hold_to_talk")
      : isRecording
        ? t("voice.click_to_mute")
        : t("voice.click_to_unmute")

  // Pulse only when:
  // 1. voice session is connected
  // 2. mic is enabled
  // 3. listening is not blocked
  // 4. actual microphone audio is being detected
  const isAudioCapturing =
    isVoiceActive && isRecording && !listeningBlocked && micLevel > 0.02;

  useEffect(() => {
    if (!isVoiceActive) return;

    if (loading || agentSpeaking || isPlaying) {
      try {
        stopCapture();
      } catch (err) {
        console.error("Failed to pause microphone capture:", err);
      }
      return;
    }

    // Keep always-on mode selected while the agent is busy. Capture resumes
    // only after the busy state clears.
    if (isRecording && !pttMode) {
      try {
        void startCapture();
      } catch (err) {
        console.error("Failed to resume microphone capture:", err);
      }
    }
  }, [
    loading,
    agentSpeaking,
    isPlaying,
    isVoiceActive,
    isRecording,
    pttMode,
    startCapture,
    stopCapture,
  ]);

  const npStateLabel =
    voiceStatus === "reconnecting"
      ? t("voice.state.reconnecting")
      : !isVoiceActive
        ? t("voice.state.idle")
        : loading
          ? t("voice.state.thinking")
          : isPlaying || agentSpeaking
            ? t("voice.state.speaking")
            : isAudioCapturing
              ? t("voice.state.listening")
              : speakingPaused && audioUrl
                ? t("voice.state.paused")
                : t("voice.state.idle")

  // useEffect(() => {
  //   if (wasVoiceActive.current && !isVoiceActive) {
  //     if (skipVoiceCloseRefresh.current) {
  //       skipVoiceCloseRefresh.current = false;
  //     } else {
  //       void onNewChat();
  //     }
  //   }
  //   wasVoiceActive.current = isVoiceActive;
  // }, [isVoiceActive, onNewChat]);

  useEffect(() => {
    if (!isVoiceActive) {
      pttHeldRef.current = false;
      setIsRecording(false); // always start each new session muted/idle
    }
  }, [isVoiceActive]);

  useEffect(() => {
    if (messages.length === 0) return;
    requestAnimationFrame(() => {
      window.scrollTo({
        top: document.documentElement.scrollHeight,
        behavior: "auto", // instant — avoids "smooth" being interrupted mid-stream by rapid token updates
      });
    });
  }, [messages, loading]);

  useEffect(() => {
    const handleOutside = (event) => {
      if (profileRef.current && !profileRef.current.contains(event.target))
        setShowProfile(false);
    };
    document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, []);

  const submit = useCallback(() => {
    const text = draft.trim();
    if (!text || loading || isVoiceActive || consentPending) return;
    pendingQueryRef.current = text;
    addMessage(text, "user");
    setDraft("");
    void sendTextMessage(text);
  }, [addMessage, consentPending, draft, isVoiceActive, loading, sendTextMessage]);

  const startLandingTextChat = useCallback(async () => {
    const text = draft.trim();
    if (!text || loading || isVoiceActive || consentPending) return;

    const nextText = text;
    pendingQueryRef.current = nextText;
    setDraft("");
    setMode("text");
    setLoading(true);
    addMessage(nextText, "user");

    try {
      const conversationId = sessionId || await onNewChat();
      // const conversationId = "1234123443ed"
      if (!conversationId) {
        throw new Error("Conversation could not be initialized.");
      }
      void sendTextMessage(nextText, conversationId);
    } catch (error) {
      console.error("Failed to start landing text chat:", error);
      setLoading(false);
      addMessage(t("chat.error_start"), "ai", { error: true });
    }
  }, [addMessage, consentPending, draft, isVoiceActive, loading, onNewChat, sendTextMessage, sessionId]);

  const selectInquiry = useCallback(
    (text) => {
      // kept for legacy use; prefer populateQuery
      if (loading || isVoiceActive || consentPending) return;
      addMessage(text, "user");
      void sendTextMessage(text);
    },
    [addMessage, consentPending, isVoiceActive, loading, sendTextMessage],
  );

  const populateQuery = useCallback(
    async (text) => {
      if (loading || isVoiceActive || consentPending) return;

      const inquiry = text.trim();
      if (!inquiry) return;

      pendingQueryRef.current = inquiry;
      setMode("text");
      setDraft("");
      setLoading(true);
      addMessage(inquiry, "user");

      try {
        const conversationId = sessionId || await onNewChat();
        // const conversationId = "1234123443ed"
        if (!conversationId) {
          throw new Error("Conversation could not be initialized.");
        }
        void sendTextMessage(inquiry, conversationId);
      } catch (error) {
        console.error("Failed to send quick inquiry:", error);
        setLoading(false);
        addMessage(
          "Unable to start the conversation. Please try again. Are you satisfied with the response?",
          "ai",
          { error: true },
        );
      }
    },
    [addMessage, consentPending, isVoiceActive, loading, onNewChat, sendTextMessage, sessionId],
  );
  
  const handlePromptAction = useCallback(
  (text, isCacheHit) => {
    if (isCacheHit) {
      // void handleSatisfactionAction(text);
      void populateQuery(text);
    } else {
      void populateQuery(text);
    }
  },
  [handleSatisfactionAction, populateQuery],
);


  const requestModeChange = useCallback(
    (nextMode) => {
      if (!nextMode || nextMode === mode) {
        setShowModeWarning(false);
        setPendingMode(null);
        return;
      }
      setPendingMode(nextMode);
      setShowModeWarning(true);
    },
    [mode],
  );

  const confirmModeChange = useCallback(async () => {
    if (!pendingMode) {
      setShowModeWarning(false);
      return;
    }

    const nextMode = pendingMode;
    stopTextStream?.();
    setLoading(false);
    setMessages([]);
    setMode(nextMode);
    setPendingMode(null);
    setShowModeWarning(false);

    if (nextMode === "text" && isVoiceActive) {
      skipVoiceCloseRefresh.current = true;
      setIsRecording(false);
      setIsPlaying(false);
      setAudioUrl(null);
      setAudioBlob(null);
      setAudioCurrentTime(0);
      setAudioDuration(0);
      if (audioRef.current) {
        audioRef.current.pause();
        audioRef.current.removeAttribute("src");
        audioRef.current.load?.();
      }
      try {
        await stopVoiceSession();
      } catch (err) {
        console.error("Failed to stop voice session:", err);
      }
    }

    if (nextMode === "text") {
      try {
        await onNewChat();
      } catch (err) {
        console.error("New chat setup failed after mode switch:", err);
      }
    }

    if (nextMode === "voice") {
      try {
        resetMicForNewVoiceSession();
        await startVoiceChat();
      } catch (err) {
        console.error("Auto-connect failed:", err);
      }
    }
  }, [isVoiceActive, onNewChat, pendingMode, resetMicForNewVoiceSession, startVoiceChat, stopVoiceSession]);

  const togglePttMode = useCallback(() => {
    setPttMode((prev) => {
      const next = !prev;
      // Switching modes mid-session: cleanly stop any active capture first
      if (isRecording) {
        try {
          stopCapture();
        } catch (err) {
          console.error(err);
        }
        setIsRecording(false);
      }
      return next;
    });
  }, [isRecording, stopCapture]);

  const handleMicClick = useCallback(async () => {
    if (!isVoiceActive || pttMode) return;

    if (isRecording) {
      try {
        stopCapture();
      } catch (err) {
        console.error(err);
      }
      setIsRecording(false);
      return;
    }

    try {
      suspendCapture();
      setIsRecording(true);

      if (loading) return;

      if (agentSpeaking || isPlaying) {
        handleInterrupt();
        await new Promise((resolve) => setTimeout(resolve, 1000)); // 1s settle delay
      }

      await startCapture();
    } catch (err) {
      console.error(err);
      setIsRecording(false);
    }
  }, [
    isVoiceActive,
    pttMode,
    isRecording,
    loading,
    agentSpeaking,
    isPlaying,
    handleInterrupt,
    startCapture,
    stopCapture,
    suspendCapture,
  ]);

  const handleDisconnect = useCallback(async () => {
    stopTextStream?.();
    setLoading(false);
    setMessages([]);
    setDraft("");
    setIsPlaying(false);
    setAudioUrl(null);
    setAudioBlob(null);
    setAudioCurrentTime(0);
    setAudioDuration(0);

    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.removeAttribute("src");
      audioRef.current.load?.();
    }

    await stopVoiceSession();
    await onNewChat();
  }, [onNewChat, stopTextStream, stopVoiceSession]);

  const conversationStarted = messages.length > 0;
  const modeSelected = mode !== null;
  const activeProgressLabel = mode === "voice"
    ? voiceProgressLabel
    : textProgressLabel;

  const inputPlaceholder = t("chat.placeholder");
  const showQuickInquiries = mode;

  const lastAgentMessageIndex = useMemo(() => {
    for (let index = messages.length - 1; index >= 0; index -= 1) {
      if (messages[index].sender !== "user" && !messages[index].streaming) {
        return index;
      }
    }
    return -1;
  }, [messages]);

  const handleModeSelection = useCallback(
    async (nextMode) => {
      if (!nextMode) return;
      stopTextStream?.();
      setLoading(false);
      setAgentSpeaking(false);

      if (mode === null) {
        setMessages([]);
        setDraft("");
        setPendingMode(null);
        setShowModeWarning(false);
        // ensure any previous voice session is stopped and player reset
        // try { stopVoiceSession(); } catch (err) { console.error("error is ",err) }
        if (isRecording) {
          try {
            stopCapture();
          } catch (err) {
            console.error("Failed to stop microphone:", err);
          }
          setIsRecording(false);
        }
        try {
          if (audioRef.current) {
            if (!audioRef.current.paused) {
              suppressPauseNotifyRef.current = true;
              audioRef.current.pause();
            }
            audioRef.current.removeAttribute("src");
            audioRef.current.load?.();
          }
        } catch (e) { }
        setAudioUrl(null);
        setAudioBlob(null);
        setAudioCurrentTime(0);
        setAudioDuration(0);
        setIsPlaying(false);
        setAgentSpeaking(false);
        setIsRecording(false);
        setMode(nextMode);
        if (nextMode === "text") {
          await onNewChat();
          return;
        }

        if (nextMode === "voice") {
          try {
            // ------------------------------------------------
            // 1. Immediately stop browser audio output
            // ------------------------------------------------
            if (audioRef.current) {
              suppressPauseNotifyRef.current = true;

              audioRef.current.muted = true;

              try {
                audioRef.current.pause();
              } catch (err) {
                console.warn("Failed to pause current audio:", err);
              }

              audioRef.current.removeAttribute("src");
              audioRef.current.load?.();
              audioRef.current.muted = false;
            }

            setIsPlaying(false);
            setAgentSpeaking(false);
            setAgentSpeakingGateRef.current?.(false);

            setAudioUrl(null);
            setAudioBlob(null);
            setAudioCurrentTime(0);
            setAudioDuration(0);

            setIsRecording(false);

            // ------------------------------------------------
            // 2. FULLY close the current voice session
            // ------------------------------------------------
            await stopVoiceSession();

            // ------------------------------------------------
            // 3. Create fresh conversation
            // ------------------------------------------------
            resetMicForNewVoiceSession();
            await startVoiceChat();
          } catch (err) {
            console.error("Failed to restart voice session:", err);
          }

          return;
        }
        return;
      }
      if (nextMode === mode) {
        setMessages([]);
        setDraft("");
        setPendingMode(null);
        setShowModeWarning(false);

        if (isRecording) {
          try {
            stopCapture();
          } catch (err) {
            console.error("Failed to stop microphone:", err);
          }
          setIsRecording(false);
        }
        // Reset voice session and player when starting a fresh chat in the same mode
        // try { stopVoiceSession(); } catch (err) { /* ignore */ }
        try {
          if (audioRef.current) {
            suppressPauseNotifyRef.current = true;

            audioRef.current.muted = true;

            try {
              audioRef.current.pause();
            } catch (err) {
              console.warn("Failed to pause current audio:", err);
            }

            audioRef.current.removeAttribute("src");
            audioRef.current.load?.();
            audioRef.current.muted = false;
          }
          setIsPlaying(false);
          setAgentSpeaking(false);
          setAgentSpeakingGateRef.current?.(false);

          setAudioUrl(null);
          setAudioBlob(null);
          setAudioCurrentTime(0);
          setAudioDuration(0);

          setIsRecording(false);
        } catch (e) { }

        if (nextMode === "text") {
          handleLogoClick();
          return;
        }

        if (nextMode === "voice") {
          try {
            // ------------------------------------------------
            // 1. Immediately stop browser audio output
            // ------------------------------------------------
            if (audioRef.current) {
              suppressPauseNotifyRef.current = true;

              audioRef.current.muted = true;

              try {
                audioRef.current.pause();
              } catch (err) {
                console.warn("Failed to pause current audio:", err);
              }

              audioRef.current.removeAttribute("src");
              audioRef.current.load?.();
              audioRef.current.muted = false;
            }

            setIsPlaying(false);
            setAgentSpeaking(false);
            setAgentSpeakingGateRef.current?.(false);

            setAudioUrl(null);
            setAudioBlob(null);
            setAudioCurrentTime(0);
            setAudioDuration(0);

            setIsRecording(false);

            // ------------------------------------------------
            // 2. FULLY close the current voice session
            // ------------------------------------------------
            await stopVoiceSession();
            resetMicForNewVoiceSession();
            await startVoiceChat();
          } catch (err) {
            console.error("Failed to restart voice session:", err);
          }

          return;
        }
        return;
      }

      requestModeChange(nextMode);
    },
    [
      mode,
      isVoiceActive,
      isRecording,
      onNewChat,
      requestModeChange,
      stopVoiceSession,
      startVoiceSession,
      stopCapture,
      resetMicForNewVoiceSession,
    ],
  );

  const stopVoiceMode = useCallback(async () => {
    try {
      // Stop microphone capture first
      try {
        stopCapture();
      } catch (err) {
        console.warn("Failed to stop microphone capture:", err);
      }

      setIsRecording(false);

      // Immediately stop any playing agent audio
      const audio = audioRef.current;

      if (audio) {
        suppressPauseNotifyRef.current = true;
        audio.muted = true;

        try {
          audio.pause();
        } catch (err) {
          console.warn("Failed to pause voice audio:", err);
        }

        audio.removeAttribute("src");
        audio.load?.();
        audio.muted = false;
      }

      // Reset audio and voice-related UI state
      setIsPlaying(false);
      setAgentSpeaking(false);
      setAgentSpeakingGateRef.current?.(false);

      setAudioUrl(null);
      setAudioBlob(null);
      setAudioCurrentTime(0);
      setAudioDuration(0);

      setLoading(false);
      setVoiceNotice("");

      // Close the WebSocket and voice resources
      await Promise.resolve(stopVoiceSession());
    } catch (err) {
      console.error("Failed to stop voice mode:", err);
    }
  }, [stopCapture, stopVoiceSession]);

  const handleLogoClick = useCallback(async () => {
    stopTextStream?.();
    setLoading(false);

    // Prevent the isVoiceActive effect from also creating another conversation.
    // Without this, onNewChat() could be called twice.
    if (isVoiceActive) {
      skipVoiceCloseRefresh.current = true;
    }

    // Stop voice mode and release microphone/WebSocket/audio resources
    await stopVoiceMode();

    // Reset chat UI
    setMessages([]);
    setDraft("");
    setMode(null);
    setPendingMode(null);
    setShowModeWarning(false);
    setShowDisconnectWarning(false);

    // Create exactly one fresh conversation
    await onNewChat();
  }, [isVoiceActive, onNewChat, stopTextStream, stopVoiceMode]);

  const handleSessionIdCopy = useCallback(async () => {
    if (!sessionId) return;

    try {
      await navigator.clipboard.writeText(sessionId);
      setSessionIdCopied(true);
      window.setTimeout(() => setSessionIdCopied(false), 2000);
    } catch (error) {
      console.error("Failed to copy conversation ID:", error);
    }
  }, [sessionId]);

  return (
    <main className="min-h-screen bg-[#faf5ea] text-gray-200 font-sans flex flex-col">
      <header className="flex items-center justify-between gap-2 border-b border-emerald-900 bg-[var(--maroon-primary)] px-3 py-2.5 sticky top-0 z-20 shrink-0 sm:px-5 md:px-8">
        <div className="flex items-center gap-2 min-w-0 sm:gap-3">
          <div className="flex h-[36px] w-[36px] shrink-0 sm:h-[42px] sm:w-[42px]">
            <img
              src={texasLogo}
              alt="Texas Roadhouse Home"
              className="h-full w-auto object-contain cursor-pointer"
              role="button"
              aria-label={t("chat.actions.go_home")}
              onClick={() => {
                // Reset UI to home state and start a fresh chat
                void handleLogoClick();
              }}
            />
          </div>
          <div className="w-7 h-7 rounded-full bg-[var(--maroon-primary)] border border-[var(--neutral-400)] grid place-items-center sm:w-8 sm:h-8">
            <img src={robotLogo} alt="Roadie Ranger" className="block h-full w-full rounded-full object-cover" />
          </div>
          <div className="min-w-0">
            <div className="font-extrabold text-[11px] leading-none sm:text-sm">
              Roadie Ranger
            </div>
            <div className="text-[9px] text-emerald-300 mt-0.5 flex items-center sm:text-[10px]">
              <span className="inline-block w-1.5 h-1.5 rounded-full bg-[var(--success-default)] mr-1.5" />{" "}
              {t("header.online")}
            </div>
            {modeSelected && sessionId && (
              <div
                className="mt-0.5 flex min-w-0 items-center gap-1 text-[8px] leading-none text-white/75 sm:max-w-[520px] sm:text-[9px]"
                title={sessionId}
                aria-label={t("chat.accessibility.conversation_id", { id: sessionId })}
              >
                <span className="shrink-0 font-semibold text-white/90">
                  ID:
                </span>
                <span
                  className="
                    min-w-0
                    max-w-[10ch]
                    truncate
                    select-all
                    cursor-text
                    sm:max-w-none
                    sm:overflow-visible
                    sm:text-clip
                    sm:whitespace-nowrap
                  "
                >
                  {sessionId}
                </span>
                <button
                  type="button"
                  onClick={() => void handleSessionIdCopy()}
                  title={sessionIdCopied ? t("chat.copied") : t("chat.actions.copy_conversation_id")}
                  aria-label={sessionIdCopied ? t("chat.accessibility.conversation_id_copied") : t("chat.actions.copy_conversation_id")}
                  className="ml-1 inline-flex h-5 w-5 shrink-0 cursor-pointer items-center justify-center rounded-full text-white/80 transition hover:bg-white/10 hover:text-white"
                >
                  {sessionIdCopied ? <FiCheck size={11} /> : <FiCopy size={11} />}
                </button>
              </div>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2 sm:gap-3">
          {mode !== "text" ? null : (
            <div className="flex items-center gap-2">
              {/* Text Chat */}
              <button
                type="button"
                title={t("chat.actions.start_new_chat")}
                onClick={() => void handleLogoClick()}
                className={`inline-flex gap-2 cursor-pointer items-center justify-center rounded-full border px-2.5 py-1.5 text-[10px] font-bold sm:px-3 sm:text-xs ${mode === "text"
                    ? "border-[var(--primary-default)] bg-[var(--primary-default)] text-white"
                    : "border-emerald-800 bg-[#102a20] text-gray-200"
                  }`}
              >
                <FiPlus className="text-[10px] sm:text-xs" />
                <FiMessageSquare className="text-xs sm:hidden" />
                <span className="hidden sm:inline">{t("header.new_chat")}</span>
              </button>

              {/* Voice Chat */}
              {/* <button
                type="button"
                title={t("chat.actions.start_voice_chat")}
                onClick={() => handleModeSelection("voice")}
                className={`inline-flex gap-2 cursor-pointer items-center justify-center rounded-full border px-2.5 py-1.5 text-[10px] font-bold sm:px-3 sm:text-xs ${
                  mode === "voice"
                    ? "border-[var(--primary-default)] bg-[var(--primary-default)] text-white"
                    : "border-emerald-800 bg-[#102a20] text-gray-200"
                }`}
              >
                <FiPlus className="text-[10px] sm:text-xs" />
                <FiMic className="text-xs sm:hidden" />
                <span className="hidden sm:inline">Voice Chat</span>
              </button> */}
            </div>
          )}

          {/* <label className="group relative inline-flex items-center">
            <span className="sr-only">Select language</span>

            <select
              aria-label="Select language"
              value={selectedLanguage}
              onChange={(event) => setSelectedLanguage(event.target.value)}
              className="cursor-pointer appearance-none rounded-full border border-white/25 bg-[var(--maroon-primary)] py-1.5 pl-8 pr-8 text-xs font-semibold tracking-wide text-white shadow-sm backdrop-blur-sm transition-all duration-200 hover:border-white/50 hover:brightness-110 focus:border-white focus:outline-none focus:ring-2 focus:ring-white/30"
            >
              <option value="en" className="bg-white p-2 font-medium text-gray-900">
                English
              </option>
              <option value="es" className="bg-white font-medium text-gray-900">
                Español
              </option>
            </select>

            <svg
              aria-hidden="true"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.5"
              strokeLinecap="round"
              strokeLinejoin="round"
              className="pointer-events-none absolute right-2.5 h-3.5 w-3.5 text-white/80 transition-transform duration-200 group-hover:text-white"
            >
              <path d="m6 9 6 6 6-6" />
            </svg>
          </label> */}
          {/* <Dropdown
            ariaLabel="Select language"
            value={selectedLanguage}
            onChange={setSelectedLanguage}
            options={[
              { value: "en", label: "English" },
              { value: "es", label: "Español" },
            ]}
          /> */}
          <Dropdown
            ariaLabel={t("header.select_language")}
            value={selectedLanguage}
            onChange={(lang) => i18n.changeLanguage(lang)}
            options={[
              { value: "en", label: "English" },
              { value: "es", label: "Español" },
            ]}
          />

          <div className="relative" ref={profileRef}>
            <button
              type="button"
              onClick={() => setShowProfile((value) => !value)}
              className="w-8 h-8 cursor-pointer rounded-full border border-yellow-400 bg-yellow-400 text-black font-bold grid place-items-center text-xs sm:w-9 sm:h-9"
            >
              {userInfo ? initials : <FaUser />}
            </button>
            {showProfile && (
              <div className="absolute right-0 top-10 min-w-[140px] overflow-hidden rounded-xl border border-gray-200 bg-white shadow-lg z-50 sm:top-12">
                <div className="border-b border-gray-100 px-4 py-3">
                  <p className="truncate text-sm font-semibold text-gray-900">
                    {userInfo || "Roadie"}
                  </p>
                  <p className="truncate text-xs text-gray-500">
                    {userEmail || ""}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={onLogout}
                  className="w-full flex items-center justify-center gap-3 px-4 py-3 text-sm text-gray-700 hover:bg-gray-100 cursor-pointer"
                >
                  <FiLogOut size={16} /> {t("header.logout")}
                </button>
              </div>
            )}
          </div>
        </div>
      </header>

      <section
        className={
          !conversationStarted && mode === null
            ? "mx-auto w-full max-w-[950px] px-3 py-6 flex-1 flex flex-col min-h-0 sm:px-4 sm:py-8 md:py-10 lg:py-5"
            : "mx-auto w-full px-3 pt-6 pb-0 flex-1 flex flex-col min-h-0 sm:px-4 sm:pt-8 md:pt-10 lg:pt-5"
        }
      >
        {!conversationStarted && !modeSelected && (
          <div className="text-center transition-all">
            <h1 className="m-0 mb-3 text-[var(--secondary-contrast)] text-2xl leading-tight font-extrabold tracking-tight sm:mb-4 sm:text-3xl md:text-4xl lg:text-5xl">
              {firstName
                ? t("landing.greeting", { name: firstName })
                : t("landing.greeting_default")}
            </h1>
            <div className="mx-auto mb-3 flex h-24 w-24 items-center justify-center sm:h-32 sm:w-32">
              <img
                src={robotLogo}
                alt="Roadie Ranger"
                className="h-full w-full rounded-full object-cover"
              />
            </div>
            <p className="text-[var(--secondary-contrast)] max-w-[750px] mx-auto mb-2 text-sm sm:mb-3 sm:text-base">
              <strong>{t("landing.intro_bold")}</strong>
              {t("landing.intro_sub")}
            </p>
            <p className="text-[var(--secondary-contrast)] max-w-[750px] mx-auto mb-3 text-sm sm:mb-4 sm:text-base">
              {t("landing.description")}
            </p>
            <div className="mt-4 text-[var(--primary-bg)] font-extrabold text-xs sm:mt-6 sm:text-sm">
              {t("landing.prompt_cta")}
            </div>
          </div>
        )}

        {!conversationStarted && !modeSelected ? null : (
          <div
            className={
              !showQuickInquiries
                ? "flex w-full min-h-0 flex-1 flex-col"
                : "flex w-full min-h-0 flex-1 flex-col gap-4 lg:flex-row lg:items-stretch"
            }
          >
            <div className={!showQuickInquiries ? "flex min-w-0 w-full flex-1 flex-col min-h-0" : "flex min-w-0 flex-1 flex-col min-h-0"}>
              <div
                className="flex min-h-0 flex-1 flex-col gap-3 overflow-visible p-1 sm:gap-4 sm:p-2 lg:pr-4"
                role="log"
                aria-live="polite"
              >
                {messages.map((item, index) => {
                  return (
                    <MessageBubble
                      key={item.id}
                      item={item}
                      mode={mode}
                      onAction={handlePromptAction}
                      onConsentComplete={handleConsentCompleted}
                      disabled={loading || isVoiceActive}
                      isLastAgentMessage={index === lastAgentMessageIndex}
                    />
                  );
                })}
                {(loading || activeProgressLabel) && (
                  <TypingIndicator label={activeProgressLabel} />
                )}
                <div ref={messagesEndRef} />
              </div>

              <section
                className={
                  !showQuickInquiries
                    ? "sticky bottom-0 z-10 mt-auto w-full shrink-0 bg-[#faf5ea] pt-2 pb-1.5"
                    : "sticky bottom-0 z-10 mt-auto w-full shrink-0 bg-[#faf5ea] pt-2 pb-1.5"
                }
              // className={
              //   !showQuickInquiries
              //     ? "sticky bottom-0 z-10 mt-auto w-full shrink-0 bg-[#faf5ea] pt-2 pb-0"
              //     : "sticky bottom-0 z-10 mt-auto w-full shrink-0 bg-[#faf5ea] pt-2 pb-0"
              // }
              >
                {mode === "text" && (
                  <div className="mb-2 flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setShowTicketModal(true)}
                      disabled={loading || isVoiceActive}
                      className="inline-flex min-h-10 w-fit cursor-pointer max-w-full items-center gap-2 rounded-xl bg-[var(--maroon-primary)] px-3 py-2 text-left text-white shadow-sm transition disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      <span className="grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-white/20">
                        <FiSearch className="h-3.5 w-3.5" aria-hidden="true" />
                      </span>
                      <span className="text-xs font-extrabold">
                        {t("tickets.status_action")}
                      </span>
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleGetAllTickets()}
                      disabled={loading || isVoiceActive}
                      className="inline-flex min-h-10 w-fit max-w-full cursor-pointer items-center gap-2 rounded-xl bg-[var(--maroon-primary)] px-3 py-2 text-left text-white shadow-sm transition disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      <span className="grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-white/20">
                        <FiTag className="h-3.5 w-3.5" aria-hidden="true" />
                      </span>
                      <span className="text-xs font-extrabold">
                        {t("tickets.all_action")}
                      </span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setShowUpdateTicketModal(true)}
                      disabled={loading || isVoiceActive}
                      className="inline-flex min-h-10 w-fit max-w-full cursor-pointer items-center gap-2 rounded-xl bg-[var(--maroon-primary)] px-3 py-2 text-left text-white shadow-sm transition disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      <span className="grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-white/20">
                        <FiEdit3 className="h-3.5 w-3.5" aria-hidden="true" />
                      </span>
                      <span className="text-xs font-extrabold">
                        {t("tickets.update_action")}
                      </span>
                    </button>
                  </div>
                )}

                <div className="flex items-end gap-2 sm:gap-3">
                  {mode === "text" && (
                    <div className="relative flex-1">
                      <textarea
                        ref={textareaRef}
                        className="block w-full min-h-[45px] max-h-[150px] resize-none overflow-y-auto rounded-2xl border border-emerald-800 bg-[#f6f1e6] px-3 py-4 pr-20 text-sm text-[var(--secondary-contrast)] placeholder:text-[var(--text-muted)] focus:outline-none disabled:cursor-not-allowed disabled:opacity-50 sm:text-base"
                        value={draft}
                        rows={1}
                        disabled={isVoiceActive || consentPending}
                        placeholder={inputPlaceholder}
                        onChange={(event) => {
                          const textarea = event.target;
                          textarea.style.height = "auto";
                          textarea.style.height = `${Math.min(
                            textarea.scrollHeight,
                            150,
                          )}px`;
                          setDraft(textarea.value);
                        }}
                        onKeyDown={(event) => {
                          if (event.key === "Enter" && !event.shiftKey) {
                            event.preventDefault();
                            if (!consentPending) void startLandingTextChat();
                          }
                        }}
                      />

                      <div className="absolute bottom-2 right-2 items-center gap-2">
                        {!draft.trim() && (
                          <button
                            type="button"
                            disabled={loading}
                            title={t("chat.actions.start_voice_chat")}
                            onClick={() => handleModeSelection("voice")}
                            className="flex h-9 w-9 items-center justify-center rounded-full bg-[var(--primary-default)] text-white transition-colors cursor-pointer disabled:opacity-50"
                            aria-label={t("chat.actions.start_voice_chat")}
                          >
                            <svg
                              viewBox="0 0 32 32"
                              width="24"
                              height="24"
                              fill="none"
                              stroke="currentColor"
                              strokeWidth="2.2"
                              strokeLinecap="round"
                              aria-hidden="true"
                            >
                              <path d="M5 13v6 M9 9v14 M13 5v22 M17 11v10 M21 8v16 M25 13v6" />
                            </svg>
                          </button>
                        )}

                        {draft.trim() && (
                          <button
                            type="button"
                            disabled={loading || isVoiceActive || consentPending}
                            onClick={() => void startLandingTextChat()
                            }
                            className="flex h-9 w-9 items-center justify-center rounded-full border cursor-pointer bg-[var(--secondary-contrast)] text-white transition hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-50"
                            aria-label={t("chat.actions.send_message")}
                          >
                            <FiArrowUp className="text-lg" />
                          </button>
                        )}
                      </div>
                    </div>
                  )}

                  {mode === "voice" && (
                    <div className="flex-1 flex flex-col gap-3 rounded-2xl border-emerald-800 bg-[#f6f1e6] p-4">
                      <div className="flex items-center gap-4">
                        <div className="flex-1">
                          <div className="flex items-center gap-3">
                            <div className="w-full" />
                          </div>
                          <div className="flex items-center justify-center">
                            <span
                              className="text-[11px] font-semibold"
                              style={{ color: "#5b8cff" }}
                            >
                              {npStateLabel}
                            </span>
                          </div>
                          <div className="relative flex min-h-14 w-full items-center justify-center">
                            <div className="flex flex-row items-center justify-center gap-6">
                              <button
                                type="button"
                                onClick={handlePlaybackToggle}
                                disabled={!audioUrl}
                                aria-label={isPlaying ? t("chat.actions.pause_response") : t("chat.actions.play_response")}
                                title={isPlaying ? t("chat.actions.pause_response") : t("chat.actions.play_response")}
                                className="flex h-11 w-11 flex-shrink-0 cursor-pointer items-center justify-center rounded-full text-white shadow-md disabled:cursor-not-allowed disabled:opacity-40"
                                style={{ background: "var(--success-default)" }}
                              >
                                {isPlaying ? <FiPause size={17} /> : <FiPlay size={15} />}
                              </button>
                              <button
                                type="button"
                                onClick={handleMicClick}
                                disabled={loading || !isVoiceActive || consentPending}
                                onMouseDown={(e) => {
                                  e.preventDefault();
                                  void beginPttCapture();
                                }}
                                onMouseUp={(e) => {
                                  e.preventDefault();
                                  endPttCapture();
                                }}
                                onMouseLeave={() => {
                                  endPttCapture();
                                }}
                                onTouchStart={(e) => {
                                  e.preventDefault();
                                  void beginPttCapture();
                                }}
                                onTouchEnd={(e) => {
                                  e.preventDefault();
                                  endPttCapture();
                                }}
                                title={
                                  consentPending
                                    ? t("voice.actions.complete_consent_to_enable_microphone")
                                    : listeningBlocked
                                      ? listeningStatusText
                                      : pttMode
                                        ? t("voice.hold_to_talk")
                                        : isRecording
                                          ? t("voice.click_to_mute")
                                          : t("voice.click_to_unmute")
                                }
                                aria-label={
                                  consentPending
                                    ? t("voice.actions.complete_consent_to_enable_microphone")
                                    : !isVoiceActive
                                      ? t("voice.actions.connect_first_to_speak")
                                      : listeningBlocked
                                        ? listeningStatusText
                                        : pttMode
                                          ? t("voice.actions.hold_to_speak")
                                          : isRecording
                                            ? t("voice.actions.click_to_mute_microphone")
                                            : t("voice.actions.click_to_unmute_microphone")
                                }
                                className={`h-11 w-11 cursor-pointer rounded-full grid place-items-center text-2xl shadow-md transition-colors ${isVoiceActive
                                    ? isRecording
                                      ? "bg-[var(--primary-default)] text-white"
                                      : "bg-[var(--primary-bg)] text-white"
                                    : "bg-[var(--primary-bg)] text-white"
                                  } ${loading || !isVoiceActive || consentPending ? "opacity-50 cursor-not-allowed" : ""} ${isAudioCapturing ? "mic-recording" : ""
                                  }`}
                              >
                                <span className="text-[17px]">
                                  {isRecording ? "🎤" : "🎙️"}
                                </span>
                              </button>
                              <button
                                type="button"
                                onClick={() => setShowDisconnectWarning(true)}
                                aria-label={t("voice.actions.close_chat")}
                                title={t("voice.actions.close_chat")}
                                className="flex h-11 w-11 flex-shrink-0 cursor-pointer items-center justify-center rounded-full text-white shadow-md transition-opacity hover:opacity-90"
                                style={{ background: "var(--danger-default)" }}
                              >
                                <FiX size={17} />
                              </button>
                            </div>
                          </div>
                          <div className="flex w-full justify-center mt-1 items-center gap-2 text-[10px] text-[var(--text-muted)]">
                            <span>
                              🎙️ {t("voice.desktop_tip_prefix")}{" "}
                              <strong>{t("voice.spacebar_key")}</strong>{" "}
                              {t("voice.desktop_tip_suffix")}{" "}
                              <span aria-hidden="true">🎧</span>{" "}
                              <strong>{t("voice.headphone_recommended")}</strong>
                            </span>
                          </div>
                        </div>
                                           </div>

                      <audio
                        ref={audioRef}
                        id="player"
                        className="hidden"
                        onLoadedMetadata={() => {
                          try {
                            setAudioDuration(audioRef.current?.duration || 0);
                          } catch (_) {
                            setAudioDuration(0);
                          }
                        }}
                        onTimeUpdate={() => {
                          try {
                            setAudioCurrentTime(audioRef.current?.currentTime || 0);
                          } catch (_) {
                            setAudioCurrentTime(0);
                          }
                        }}
                        onPlaying={() => {
                          setIsPlaying(true);
                          notifyPlaybackStarted();
                          setAgentSpeaking(true);
                          setAgentSpeakingGate?.(true);
                          playbackEndedNotifiedRef.current = false;
                        }}
                        onWaiting={() => {
                          setIsPlaying(false);
                        }}
                        onPause={() => {
                          setIsPlaying(false);
                          setAgentSpeakingGate?.(false);
                          if (suppressPauseNotifyRef.current) {
                            suppressPauseNotifyRef.current = false;
                            return;
                          }
                          if (!playbackEndedNotifiedRef.current) {
                            playbackEndedNotifiedRef.current = true;
                            notifyPlaybackEnded();
                            setAgentSpeaking(false);
                          }
                        }}
                        onEnded={() => {
                          setIsPlaying(false);
                          setAgentSpeakingGate?.(false);
                          if (!playbackEndedNotifiedRef.current) {
                            playbackEndedNotifiedRef.current = true;
                            notifyPlaybackEnded();
                            setAgentSpeaking(false);
                          }
                        }}
                      />
                    </div>
                  )}
                </div>
                {/* <p
                  className="mt-1.5 px-1 text-center text-[10px] leading-4 text-[var(--text-muted)] sm:text-[11px]"
                  role="note"
                >
                  <span className="font-semibold">{t("landing.disclaimer_label")}: </span>
                  <span className="italic">{t("landing.recording_disclaimer")}</span>
                </p> */}
              </section>
            </div>

            {showQuickInquiries && (
              <aside className="hidden shrink-0 lg:block lg:w-[320px] lg:sticky lg:top-[108px] pb-3 lg:self-start lg:h-[calc(100vh-108px)] xl:w-[360px]">
                <div className="flex h-full min-h-0 flex-col overflow-hidden rounded-2xl border border-emerald-800 bg-[#f8f2e8] shadow-sm">
                  <div className="flex shrink-0 items-center gap-2 px-3 pt-3 pb-2">
                    <span className="text-base" aria-hidden="true">⚡</span>
                    <h5 className="text-[10px] font-extrabold uppercase tracking-[0.18em] text-[var(--primary-bg)]">
                      {t("chat.quick_inquiries_title")}
                    </h5>
                  </div>

                  <div className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto px-3 pb-3 [scrollbar-gutter:stable]">
                    {(t("quick_inquiries", { returnObjects: true }) || []).map((inquiry) => (
                      <button
                        key={inquiry.text}
                        type="button"
                        onClick={() => {
                          if (mode === "voice" || consentPending) return;
                          populateQuery(inquiry.text);
                        }}
                        disabled={mode === "voice" || consentPending}
                        className={`w-full rounded-xl border border-[var(--primary-default)] bg-[var(--primary-contrast)] p-3 text-left transition hover:opacity-95 ${mode === "voice" || consentPending ? "opacity-50 cursor-not-allowed" : "cursor-pointer"}`}
                      >
                        {/* {inquiry.category && (
                          <div className="mb-1 text-[9px] font-bold uppercase tracking-[0.12em] text-[var(--primary-bg)]">
                            {inquiry.category}
                          </div>
                        )} */}
                        <div
                          className={`text-[11px] font-medium leading-relaxed text-[var(--secondary-contrast)] ${mode === "voice" ? "italic" : ""
                            }`}
                        >
                          {mode === "voice" ? `“${inquiry.text}”` : inquiry.text}
                        </div>
                      </button>
                    ))}
                  </div>
                </div>
              </aside>
            )}
          </div>
        )}

        {mode === null && (
          <div className="w-full flex flex-col justify-center px-2 py-3 sm:px-4 sm:py-4 mt-4">
            <div className="relative w-full">
              <textarea
                ref={textareaRef}
                className="block w-full min-h-[56px] max-h-[150px] resize-none overflow-y-auto rounded-2xl border border-emerald-800 bg-[#f6f1e6] px-3 py-4 pr-20 text-sm text-[var(--secondary-contrast)] placeholder:text-[var(--text-muted)] focus:outline-none sm:text-base"
                value={draft}
                rows={1}
                disabled={isVoiceActive}
                placeholder={inputPlaceholder}
                onChange={(event) => {
                  const textarea = event.target;
                  textarea.style.height = "auto";
                  textarea.style.height = `${Math.min(
                    textarea.scrollHeight,
                    150,
                  )}px`;
                  setDraft(textarea.value);
                }}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    void startLandingTextChat();
                  }
                }}
              />

              <div className="absolute bottom-2 right-2 items-center gap-2">
                {!draft.trim() && (
                  <button
                    type="button"
                    disabled={loading}
                    onClick={() => handleModeSelection("voice")}
                    title={t("chat.actions.start_voice_chat")}
                    className="flex h-9 w-9 items-center justify-center rounded-full bg-[var(--primary-default)] text-white transition-colors cursor-pointer disabled:opacity-50"
                    aria-label={t("chat.actions.start_voice_chat")}
                  >
                    <svg
                      viewBox="0 0 32 32"
                      width="24"
                      height="24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2.2"
                      strokeLinecap="round"
                      aria-hidden="true"
                    >
                      <path d="M5 13v6 M9 9v14 M13 5v22 M17 11v10 M21 8v16 M25 13v6" />
                    </svg>
                  </button>
                )}

                {draft.trim() && (
                  <button
                    type="button"
                    disabled={loading || isVoiceActive}
                    onClick={() => void startLandingTextChat()}
                    className="flex h-9 w-9 items-center justify-center rounded-full border cursor-pointer bg-[var(--secondary-contrast)] text-white transition hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-50"
                    aria-label={t("chat.actions.send_message")}
                  >
                    <FiArrowUp className="text-lg" />
                  </button>
                )}
              </div>
            </div>

            <section className="mt-3" aria-labelledby="my-tickets-heading">
              <div
                id="my-tickets-heading"
                role="heading"
                aria-level="2"
                className="mb-2 flex items-center gap-1.5 text-[10px] font-extrabold uppercase tracking-wide text-[var(--maroon-primary)]"
              >
                <FiTag className="h-3 w-3" aria-hidden="true" />
                    <span>{t("tickets.heading")}</span>
              </div>
              <div className="flex flex-wrap items-start gap-2">
                <button
                  type="button"
                  onClick={() => setShowTicketModal(true)}
                  disabled={loading || isVoiceActive}
                  className="group inline-flex cursor-pointer min-h-[60px] w-fit max-w-full items-center gap-2.5 rounded-xl bg-[var(--maroon-primary)] px-3 py-2 text-left text-white shadow-sm transition disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-white/20">
                    <FiSearch className="h-4 w-4" aria-hidden="true" />
                  </span>
                  <span className="flex flex-col gap-0.5">
                    <span className="text-sm font-extrabold">{t("tickets.status_action")}</span>
                    <span className="text-[11px] text-white/85">{t("tickets.status_subtitle")}</span>
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => void handleGetAllTickets()}
                  disabled={loading || isVoiceActive}
                  className="group inline-flex min-h-[60px] w-fit max-w-full items-center gap-2.5 rounded-xl bg-[var(--maroon-primary)] px-3 py-2 text-left text-white shadow-sm transition disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-white/20">
                    <FiTag className="h-4 w-4" aria-hidden="true" />
                  </span>
                  <span className="flex flex-col gap-0.5">
                    <span className="text-sm font-extrabold">{t("tickets.all_action")}</span>
                    <span className="text-[11px] text-white/85">{t("tickets.all_subtitle")}</span>
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => setShowUpdateTicketModal(true)}
                  disabled={loading || isVoiceActive}
                  className="group inline-flex cursor-pointer min-h-[60px] w-fit max-w-full items-center gap-2.5 rounded-xl bg-[var(--maroon-primary)] px-3 py-2 text-left text-white shadow-sm transition disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-white/20">
                    <FiEdit3 className="h-4 w-4" aria-hidden="true" />
                  </span>
                  <span className="flex flex-col gap-0.5">
                    <span className="text-sm font-extrabold">{t("tickets.update_action")}</span>
                    <span className="text-[11px] text-white/85">{t("tickets.update_subtitle")}</span>
                  </span>
                </button>
              </div>
            </section>

            <section className="mt-4" aria-labelledby="popular-questions-heading">
              <div
                id="popular-questions-heading"
                role="heading"
                aria-level="2"
                className="mb-2 flex items-center gap-1.5 text-[10px] font-extrabold uppercase tracking-wide text-[var(--tertiary-tint)]"
              >
                <span aria-hidden="true">⚡</span>
                <span>{t("tickets.popular_questions")}</span>
              </div>
              <div className="flex flex-wrap items-center justify-center gap-2">
                {(t("quick_inquiries", { returnObjects: true }) || []).map((inquiry) => (
                  <button
                    key={inquiry.text}
                    type="button"
                    onClick={() => {
                      if (mode === "voice") return;
                      populateQuery(inquiry.text);
                    }}
                    disabled={mode === "voice"}
                    className={`rounded-full border border-[var(--primary-default)] bg-[var(--primary-contrast)] px-3 py-2 text-left text-[11px] font-medium text-[var(--secondary-contrast)] transition hover:opacity-95 ${mode === "voice" ? "opacity-50 cursor-not-allowed" : "cursor-pointer"}`}
                  >
                    {inquiry.text}
                  </button>
                ))}
              </div>
            </section>
          </div>
        )}

        {/* Mode switch warning popup */}
        {/* Mode switch warning popup */}
        <WarningPopUp
          isOpen={showModeWarning}
          onClose={() => {
            setPendingMode(null);
            setShowModeWarning(false);
          }}
          onContinue={confirmModeChange}
          message={
            pendingMode === "voice"
              ? t("warnings.switch_to_voice")
              : pendingMode === "text"
                ? t("warnings.switch_to_text")

                : t("warnings.switch_default")
          }
        />

        {/* Disconnect warning popup */}
        <WarningPopUp
          isOpen={showDisconnectWarning}
          onClose={() => {
            setShowDisconnectWarning(false);
          }}
          onContinue={() => {
            setShowDisconnectWarning(false);
            void handleLogoClick();
          }}
          message={t("warnings.close_voice")}
          continueLabel={t("warnings.continue")}
        />

        <WarningPopUp
          isOpen={Boolean(voiceNotice)}
          onClose={() => setVoiceNotice("")}
          message={voiceNotice}
          singleAction
          cancelLabel={t("warnings.dismiss")}
        />

        <TicketLookupModal
          isOpen={showTicketModal}
          onClose={() => setShowTicketModal(false)}
          onSuccess={handleTicketSuccess}
          conversationId={getTextConversationId() || sessionId || ""}
          getConversationId={getTicketConversationId}
          getInteractionId={getTextInteractionId}
          getPreviousResponseId={getTextPreviousResponseId}
          onResponseMetadata={updateTextConversationContext}
        />
        <UpdateTicketModal
          isOpen={showUpdateTicketModal}
          onClose={() => setShowUpdateTicketModal(false)}
          onSuccess={handleUpdateTicketSuccess}
          conversationId={getTextConversationId() || sessionId || ""}
          getConversationId={getTicketConversationId}
          getInteractionId={getTextInteractionId}
          getPreviousResponseId={getTextPreviousResponseId}
          onResponseMetadata={updateTextConversationContext}
        />
        

      </section>

      {/* {mode === null && (
        <footer
          className="fixed bottom-0 left-1/2 z-30 w-[calc(100%-1.5rem)] max-w-[950px] -translate-x-1/2 bg-[#faf5ea] px-3 py-1 text-center text-[10px] leading-4 text-[var(--text-muted)] sm:w-[calc(100%-2rem)] sm:px-5 sm:text-[11px]"
          role="note"
        >
          <span className="font-semibold">{t("landing.disclaimer_label")}: </span>
          <span className="italic">{t("landing.recording_disclaimer")}</span>
        </footer>
      )} */}
    </main>
  );
}

const LandingPage = () => {
  const { userInfo, userEmail, handleLogout } = useUser();
  const [sessionId, setSessionId] = useState("");

  const handleNewChat = useCallback(async () => {
    try {
      const apiBase = (import.meta.env.VITE_API_BASE || "").replace(/\/+$/, "");
      // const apiBase = "http://127.0.0.1:8000"

      const response = await fetch(`${apiBase || ""}/api/get_conversation_id`, {
        method: "GET",
        credentials: "include",
      });
      if (response.status === 401) {
        await handleLogout();
        return "";
      }
      if (response.ok) {
        const data = await response.json();

        const conversationId = data.conversation_id || "";
        setSessionId(conversationId);
        return conversationId;
      }
    } catch (error) {
      console.error("Failed to start new chat session:", error);
    }
    return "";
  }, [handleLogout]);

  // useEffect(() => {
  //   void handleNewChat();
  // }, [handleNewChat]);

  const firstName = useMemo(
    () => (userInfo ? userInfo.split(" ")[0] : "Roadie"),
    [userInfo],
  );
  const initials = useMemo(() => {
    if (!userInfo) return "";
    const parts = userInfo.trim().split(/\s+/);
    const first = parts[0] ? parts[0][0] : "";
    const second = parts[1] ? parts[1][0] : "";
    const combined = (first + second).toUpperCase();
    return combined || (first || "").toUpperCase();
  }, [userInfo]);

  return (
    <ChatExperience
      firstName={firstName}
      userInfo={userInfo}
      userEmail={userEmail}
      initials={initials}
      sessionId={sessionId}
      onNewChat={handleNewChat}
      onLogout={handleLogout}
    />
  );
};

export default LandingPage;
