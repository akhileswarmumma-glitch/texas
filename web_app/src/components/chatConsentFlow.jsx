import { useEffect, useState, useRef, useMemo } from "react";
import { useTranslation } from "react-i18next";
import { useUser } from "../context/UserContext.jsx";

const ALL_TOOLS = [
  {
    key: "snow_mcp",
    toolId: "snow",
    toolName: "Snow-Check-Consent",
    name: "ServiceNow Support",
    desc: "Access knowledge articles and manage support tickets.",
  },
  {
    key: "tool_2",
    toolId: "ai-search",
    toolName: "AI-Search-Check-Consent",
    name: "Knowledge Search",
    desc: "Find relevant knowledge resources for your questions.",
  },
];

const API_BASE = (import.meta.env.VITE_API_BASE || "").replace(/\/+$/, "");
const CONSENT_API = API_BASE
  ? `${API_BASE}/api/consent/verify-direct`
  : "/api/consent/verify-direct";

const PROJECT_ENDPOINT = (import.meta.env.VITE_PROJECT_ENDPOINT || "").replace(
  /\/+$/,
  ""
);

const POPUP_TIMEOUT_MS = 5 * 60 * 1000;

const iconBase =
  "flex shrink-0 items-center justify-center h-[32px] w-[32px] rounded-full border-[2px] font-bold text-xs";

const iconStyle = (s) => {
  if (s === "ok")
    return "border-[var(--success-default)] bg-[var(--success-default)] text-[var(--white-100)]";
  if (s === "needs" || s === "error")
    return "border-[var(--warning-default)] bg-[var(--neutral-200)] text-[var(--warning-default)]";
  return "border-[var(--neutral-300)] bg-[var(--neutral-200)] text-[var(--text-muted)]";
};

const Spinner = () => (
  <span
    aria-hidden="true"
    className="inline-block h-[13px] w-[13px] mr-1.5 align-[-2px] rounded-full border-2 border-[var(--primary-lighter)] border-r-transparent animate-spin"
  />
);

const ChatConsentFlow = ({
  missingTools = [],
  initialLink = "",
  subtitleKey = "consent.in_chat_consent_card_sub_title",
  subtitleLanguage,
  onComplete,
}) => {
  const { t, i18n } = useTranslation();
  const subtitleT = subtitleLanguage
    ? i18n.getFixedT(subtitleLanguage)
    : t;
  const { handleLogout } = useUser();

  const tools = useMemo(() => {
    if (!Array.isArray(missingTools) || missingTools.length === 0) {
      return [];
    }
    const normalized = missingTools.map((id) =>
      String(id).trim().toLowerCase().replace(/_/g, "-")
    );
    return ALL_TOOLS.filter((item) =>
      normalized.includes(item.toolId.toLowerCase())
    );
  }, [missingTools]);

  const [status, setStatus] = useState(() =>
    tools.map((_, i) => (i === 0 ? "checking" : "pending"))
  );
  const [links, setLinks] = useState(() =>
    tools.map((_, i) => (i === 0 && initialLink ? initialLink : ""))
  );
  const [cur, setCur] = useState(0);
  const [verifyFailed, setVerifyFailed] = useState(false);
  const [allCompleted, setAllCompleted] = useState(false);

  const hasRun = useRef(false);
  const activePopupCleanupRef = useRef(null);
  const inFlightToolRef = useRef(null);
  const completedFiredRef = useRef(false);

  useEffect(() => {
    return () => {
      if (activePopupCleanupRef.current) {
        activePopupCleanupRef.current();
      }
    };
  }, []);

  const setToolStatus = (i, value) =>
    setStatus((prev) => prev.map((s, idx) => (idx === i ? value : s)));

  const setToolLink = (i, value) =>
    setLinks((prev) => prev.map((l, idx) => (idx === i ? value : l)));

  const verifyTool = async (toolId) => {
    const response = await fetch(CONSENT_API, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Accept-Language": i18n.language,
      },
      credentials: "include",
      body: JSON.stringify({ tool: toolId }),
    });
    if (response.status === 401) {
      if (activePopupCleanupRef.current) {
        activePopupCleanupRef.current();
      }
      if (typeof handleLogout === "function") {
        handleLogout();
      }
      const err = new Error("Unauthorized");
      err.isUnauthorized = true;
      throw err;
    }
    if (!response.ok) {
      throw new Error(`Consent check failed: ${response.status}`);
    }
    return response.json();
  };


  const runChecks = async (start = 0, afterConsent = false) => {
    if (tools.length === 0) {
      if (!completedFiredRef.current && typeof onComplete === "function") {
        completedFiredRef.current = true;
        onComplete();
      }
      return;
    }
    if (activePopupCleanupRef.current) {
      activePopupCleanupRef.current();
    }
    setVerifyFailed(false);
    setStatus((prev) =>
      prev.map((s, idx) =>
        idx < start
          ? s
          : idx === start
          ? afterConsent
            ? "verify"
            : "checking"
          : "pending"
      )
    );
    setLinks((prev) => prev.map((l, idx) => (idx < start ? l : "")));

    for (let i = start; i < tools.length; i++) {
      const isVerify = afterConsent && i === start;

      setCur(i);
      setToolStatus(i, isVerify ? "verify" : "checking");

      try {
        const data = await verifyTool(tools[i].toolId);

        if (data.consent_required) {
          setToolLink(i, data.consent_link || (i === 0 ? initialLink : ""));
          if (isVerify) {
            setVerifyFailed(true);
          }
          setToolStatus(i, "needs");
          return;
        }

        setToolStatus(i, "ok");
      } catch (error) {
        console.error("Consent check failed:", error);
        setToolStatus(i, "error");
        return;
      }
    }

    setAllCompleted(true);
    if (!completedFiredRef.current && typeof onComplete === "function") {
      completedFiredRef.current = true;
      onComplete();
    }
  };

  // Opens an app-controlled popup window and watches for /consent/done or manual close
  const openConsentPopup = (consentLink, consentDoneUrl) => {
    return new Promise((resolve) => {
      const width = 650;
      const height = 600;
      const margin = 24;
      const left = Math.max(
        window.screenX,
        window.screenX + window.outerWidth - width - margin
      );
      const top =
        window.screenY + Math.max(0, (window.outerHeight - height) / 2);
      const features = `width=${width},height=${height},left=${left},top=${top},resizable=yes,scrollbars=yes`;
      const popup = window.open(consentLink, "mcp_consent_window", features);

      if (!popup) {
        resolve("cancelled");
        return;
      }

      let settled = false;
      const finish = (result) => {
        if (settled) return;
        settled = true;
        window.clearInterval(pollId);
        window.clearTimeout(timeoutId);
        activePopupCleanupRef.current = null;
        if (!popup.closed) {
          popup.close();
        }
        resolve(result);
      };

      activePopupCleanupRef.current = () => finish("manual");

      const pollId = window.setInterval(() => {
        if (popup.closed) {
          finish("closed");
          return;
        }
        try {
          const currentUrl = popup.location.href;
          if (
            currentUrl &&
            ((consentDoneUrl && currentUrl.startsWith(consentDoneUrl)) ||
              currentUrl.includes("/consent/done"))
          ) {
            finish("completed");
          }
        } catch {
          // Expected while on cross-origin Entra / Azure consent pages
        }
      }, 300);

      const timeoutId = window.setTimeout(() => {
        finish("timeout");
      }, POPUP_TIMEOUT_MS);
    });
  };

  // Launches popup with single-flight guard and auto-verifies on close/done
  const handleProceedClick = async (index) => {
    const link = links[index];
    const toolKey = tools[index].key;

    if (!link || inFlightToolRef.current === toolKey) return;

    inFlightToolRef.current = toolKey;
    setVerifyFailed(false);
    setToolStatus(index, "popup");

    const consentDoneUrl = PROJECT_ENDPOINT
      ? `${PROJECT_ENDPOINT}/consent/done`
      : "";

    try {
      const outcome = await openConsentPopup(link, consentDoneUrl);

      if (
        outcome === "completed" ||
        outcome === "closed" ||
        outcome === "timeout" ||
        outcome === "manual"
      ) {
        await runChecks(index, true);
      } else {
        setVerifyFailed(true);
        setToolStatus(index, "needs");
      }
    } finally {
      inFlightToolRef.current = null;
    }
  };

  // Manual fallback verification if user clicks Verify Consent while popup is still open
  const handleVerifyClick = (index) => {
    if (activePopupCleanupRef.current) {
      activePopupCleanupRef.current();
    }
    void runChecks(index, true);
  };

  useEffect(() => {
    if (hasRun.current) return;
    hasRun.current = true;
    void runChecks();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (tools.length === 0) {
    return null;
  }

  if (allCompleted) {
    return (
      <div className="mt-3 flex items-center gap-2 rounded-xl border border-[var(--success-default)]/40 bg-[var(--white-100)] px-3.5 py-2.5 text-xs font-bold text-[var(--success-default)]">
        <span>✓</span>
        <span>
          {t("consent.all_completed", {
            defaultValue: "Tool access verified.",
          })}
        </span>
      </div>
    );
  }

  return (
    <div className="mt-3 w-full max-w-[520px] rounded-[16px]">
      {/* Header */}
      <div>
        {/* <h6 className="text-sm font-extrabold text-[var(--tertiary-contrast)]">
          {t("consent.in_chat_consent_card_title", {
            defaultValue: "Connect your services",
          })}
        </h6> */}
        <p className="mt-1.5 text-xs text-[var(--text-body)] leading-snug">
          {subtitleT(subtitleKey, {
            defaultValue:
              "Authorize Roadie Ranger to access these services on your behalf.",
          })}
        </p>
      </div>

      {/* Tool Rows */}
      <div className="flex flex-col gap-3 mt-3">
        {tools.map((tItem, i) => {
          const s = status[i];
          const isActive = i === cur && s !== "ok";
          const toolTitle = t(`consent.tools.${tItem.key}.name`, {
            defaultValue: tItem.name,
          });
          const toolDesc = t(`consent.tools.${tItem.key}.desc`, {
            defaultValue: tItem.desc,
          });

          const isChecking = s === "checking";
          const isNeedsConsent = s === "needs";
          const isPopupOpen = s === "popup";
          const isVerifying = s === "verify";

          if (isActive) {
            return (
              <div
                key={tItem.key}
                className="rounded-[12px] overflow-hidden bg-[var(--white-100)] border border-[var(--primary-lighter)]"
              >
                {/* Error State */}
                {s === "error" && (
                  <div className="px-3.5 py-2.5 flex items-center justify-between gap-2">
                    <span className="text-[11px] text-[var(--danger-default)] font-semibold">
                      {t("consent.actions.error_message", {
                        defaultValue: "Could not verify {{toolName}}.",
                        toolName: toolTitle,
                      })}
                    </span>
                    <button
                      type="button"
                      onClick={() => void runChecks(i)}
                      className="text-[10px] px-3 py-1.5 rounded-[5px] font-extrabold text-[var(--white-100)] bg-[var(--tertiary-shade)] cursor-pointer shrink-0"
                    >
                      {t("consent.actions.retry_btn", {
                        defaultValue: "Retry",
                      })}
                    </button>
                  </div>
                )}

                {/* Unified Single-Step Authorization: Checking -> Proceed -> Verify -> Loader */}
                {(isChecking ||
                  isNeedsConsent ||
                  isPopupOpen ||
                  isVerifying) && (
                  <div className="px-3.5 py-3 flex gap-3">
                    <div
                      aria-hidden="true"
                      className={`w-[26px] h-[26px] rounded-full flex items-center justify-center shrink-0 text-[11px] font-bold transition-colors ${
                        s === "ok"
                          ? "bg-[var(--success-default)] text-[var(--white-100)]"
                          : "bg-[var(--neutral-200)] text-[var(--text-muted)] border border-[var(--neutral-300)]"
                      }`}
                    >
                      {i + 1}
                    </div>

                    <div className="flex-1 flex flex-col gap-1.5 min-w-0">
                      <div className="flex flex-wrap items-center justify-between gap-1.5">
                        <span className="text-[10px] font-extrabold tracking-wider text-[var(--black-900)] uppercase">
                          {toolTitle}
                        </span>

                        <span className="px-2 py-0.5 rounded-full bg-[var(--neutral-200)] text-[var(--text-muted)] text-[10px] font-semibold border border-dashed border-[var(--neutral-400)] inline-flex items-center">
                          {isPopupOpen
                            ? t("consent.in_progress", {
                                defaultValue: "In Progress",
                              })
                            : isVerifying
                            ? t("consent.status.verifying", {
                                defaultValue: "Verifying...",
                              })
                            : t("consent.step_not_completed", {
                                defaultValue: "Not completed",
                              })}
                        </span>
                      </div>

                      <div className="text-[11px] text-[var(--text-muted)] leading-snug">
                        {isPopupOpen
                          ? t("consent.step2.desc", {
                              defaultValue:
                                "Automatically verifies consent once the popup closes, or click below to verify now.",
                            })
                          : toolDesc}
                      </div>

                      {/* Loader shown below description while checking consent */}
                      {isChecking && (
                        <div className="flex items-center mt-0.5 text-[11px] font-medium text-[var(--text-muted)]">
                          <Spinner />
                          <span>
                            {t("consent.status.checking", {
                              defaultValue: "Checking Consent...",
                            })}
                          </span>
                        </div>
                      )}

                      {verifyFailed && (
                        <p className="text-[11px] text-[var(--danger-default)] font-semibold">
                          {t("consent.actions.needs_notice", {
                            defaultValue:
                              "Authorization not detected yet. Please proceed to consent in the popup window and try again.",
                          })}
                        </p>
                      )}

                      {/* 1. Consent required: show Proceed to Consent button */}
                      {isNeedsConsent && (
                        <button
                          type="button"
                          onClick={() => void handleProceedClick(i)}
                          disabled={!links[i]}
                          className="self-start mt-0.5 text-[10px] px-3.5 py-2 rounded-[5px] font-extrabold text-[var(--white-100)] bg-[var(--tertiary-shade)] cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                        >
                          {t("consent.actions.provide_consent_btn", {
                            defaultValue: "Proceed to Consent",
                            toolName: toolTitle,
                          })}{" "}
                          ↗
                        </button>
                      )}

                      {/* 2. After clicking Proceed: hide Proceed button and show Verify Consent button */}
                      {isPopupOpen && (
                        <>
                            <div className="flex items-center mt-1 text-[length:var(--body-xs-size)] font-medium text-[var(--text-muted)]">
                            <Spinner />
                            <span>
                                {t("consent.actions.authorization_open", {
                                defaultValue: "Authorization open...",
                                })}
                            </span>
                            </div>
                            {/* <button
                            type="button"
                            onClick={() => handleVerifyClick(i)}
                            className="self-start mt-1 text-[10px] px-4 py-2.5 rounded-[5px] font-extrabold text-[var(--white-100)] bg-[var(--success-default)] cursor-pointer"
                            >
                            {t("consent.actions.verify_consent_btn", {
                                defaultValue: "Verify Consent",
                            })}
                            </button> */}
                        </>
                      )}

                      {/* 3. Auto-submit or manual Verify clicked: show loader */}
                      {isVerifying && (
                        <div className="flex items-center mt-0.5 text-[11px] font-medium text-[var(--text-muted)]">
                          <Spinner />
                          <span>
                            {t("consent.actions.verifying_message", {
                              defaultValue: "Verifying {{toolName}}...",
                              toolName: toolTitle,
                            })}
                          </span>
                        </div>
                      )}
                    </div>
                  </div>
                )}
              </div>
            );
          }

          return (
            <div
              key={tItem.key}
              className="flex items-center gap-2.5 rounded-[10px] bg-[var(--white-100)] px-3 py-2 border border-[var(--neutral-300)]"
            >
              <div className={`${iconBase} ${iconStyle(s)}`} aria-hidden="true">
                {i + 1}
              </div>
              <div className="flex-1 min-w-0">
                <div className="text-xs font-bold text-[var(--black-900)] leading-tight">
                  {toolTitle}
                </div>
                <div className="text-[11px] leading-snug text-[var(--text-muted)]">
                  {toolDesc}
                </div>
              </div>
              <div className="ml-auto text-right text-[11px] leading-snug text-[var(--text-muted)]">
                {s === "ok" ? (
                  <span className="px-2 py-0.5 rounded-full bg-[var(--success-default)]/15 text-[var(--success-default)] text-[10px] font-bold">
                    ✓{" "}
                    {t("consent.step_completed", {
                      defaultValue: "Completed",
                    })}
                  </span>
                ) : (
                  t(`consent.status.${s}`, { defaultValue: "Pending" })
                )}
              </div>
            </div>
          );
        })}

        <div className="text-[11px] leading-snug text-[var(--text-muted)]">
          {t("consent.consent_description", {
            defaultValue:
              "The consent page opens in a separate window. After it closes, we'll automatically verify access.",
          })}
        </div>
      </div>
    </div>
  );
};

export default ChatConsentFlow;