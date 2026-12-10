import { useEffect, useState, useRef, useMemo } from "react";
import { useTranslation } from "react-i18next";
import { FiLock } from "react-icons/fi";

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
  ? `${API_BASE}/get_consent`
  : "http://127.0.0.1:8000/get_consent";

const PROJECT_ENDPOINT = (import.meta.env.VITE_PROJECT_ENDPOINT || "").replace(
  /\/+$/,
  ""
);

const POPUP_TIMEOUT_MS = 1 * 60 * 1000;

const ICON = {
  pending: "-",
  checking: "..",
  needs: "!",
  popup: "..",
  verify: "..",
  ok: "✓",
  error: "!",
};

const iconBase =
  "flex shrink-0 items-center justify-center h-[32px] w-[32px] rounded-full border-[2px] font-bold text-xs";

const iconStyle = (s) => {
  if (s === "ok")
    return "border-[var(--success-default)] bg-[var(--success-default)] text-[var(--success-contrast)]";
  if (s === "needs" || s === "error")
    return "border-[var(--warning-default)] text-[var(--warning-default)]";
  if (s === "popup")
    return "border-[var(--maroon-primary)] text-[var(--maroon-primary)]";
  if (s === "pending")
    return "border-[var(--neutral-400)] text-[var(--text-muted)]";
  return "border-[var(--primary-lighter)] text-[var(--primary-lighter)]";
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
  onComplete,
}) => {
  const { t, i18n } = useTranslation();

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

  const totalServices = tools.length;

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

  const verifyTool = async (toolId, toolName) => {
    const response = await fetch(CONSENT_API, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Accept-Language": i18n.language,
      },
      credentials: "include",
      body: JSON.stringify({ tool: toolId, agent_name: toolName }),
    });
    if (!response.ok) {
      throw new Error(`Consent check failed: ${response.status}`);
    }
    return response.json();
  };

  const runChecks = async (start = 0, afterConsent = false) => {
    if (tools.length === 0) {
    //   setAllCompleted(true);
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
        const data = await verifyTool(tools[i].toolId, tools[i].toolName);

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
      const width = 520;
      const height = 600;
      const left = window.screenX + Math.max(0, (window.outerWidth - width) / 2);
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

      activePopupCleanupRef.current = () => finish("cancelled");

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

      if (outcome === "completed" || outcome === "closed") {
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

  const completedServicesCount = status.filter((s) => s === "ok").length;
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
    <div className="mt-3 w-full max-w-[520px] rounded-[16px] border border-[var(--neutral-300)] bg-[var(--white-100)] p-4 shadow-sm">
      {/* Header */}
      <div className="flex items-start justify-between gap-2">
        <div>
          <h4 className="text-sm font-extrabold text-[var(--primary-lighter)]">
            {t("consent.card_title", {
              defaultValue: "Tool Authorization Required",
            })}
          </h4>
          <p className="mt-0.5 text-[11px] text-[var(--text-muted)]">
            {t("consent.services_progress", {
              defaultValue: "{{done}} of {{total}} services completed",
              done: completedServicesCount,
              total: totalServices,
            })}
          </p>
        </div>
      </div>

      {/* Segmented Service Progress Bar */}
      <div className="flex gap-[6px] my-3">
        {tools.map((tItem, i) => {
          const s = status[i];
          const cls =
            s === "ok"
              ? "bg-[var(--success-default)] border-[var(--success-default)]"
              : i === cur
              ? "bg-[var(--success-tint)]/35 border-[var(--success-default)]"
              : "bg-[var(--neutral-200)] border-[var(--neutral-300)]";
          return (
            <div
              key={tItem.key}
              className={`flex-1 h-[5px] rounded-[3px] border transition-colors ${cls}`}
            />
          );
        })}
      </div>

      {/* Tool Rows */}
      <div className="flex flex-col gap-2.5">
        {tools.map((tItem, i) => {
          const s = status[i];
          const isActive = i === cur && s !== "ok";
          const toolTitle = t(`consent.tools.${tItem.key}.name`, {
            defaultValue: tItem.name,
          });
          const toolDesc = t(`consent.tools.${tItem.key}.desc`, {
            defaultValue: tItem.desc,
          });

          const isNeedsConsent = s === "needs";
          const isPopupOpen = s === "popup";
          const isVerifying = s === "verify";

          if (isActive) {
            return (
              <div
                key={tItem.key}
                className="rounded-[12px] overflow-hidden bg-[var(--white-100)] border-2 border-[var(--primary-lighter)]"
              >
                {/* Active Tool Header */}
                <div className="px-3.5 py-2.5 bg-[var(--main-bg)] flex items-start justify-between gap-2">
                  <div className="flex flex-col gap-0.5 min-w-0">
                    <span className="text-[10px] font-extrabold uppercase tracking-wider text-[var(--text-muted)]">
                      {t("consent.service_label", {
                        defaultValue: "SERVICE {{current}} OF {{total}}",
                        current: i + 1,
                        total: totalServices,
                      })}
                    </span>
                    <div className="text-xs font-bold text-[var(--black-900)] leading-tight">
                      {toolTitle}
                    </div>
                    <div className="text-[11px] leading-snug text-[var(--text-muted)]">
                      {toolDesc}
                    </div>
                  </div>

                  <span className="shrink-0 px-2 py-0.5 rounded-full text-[10px] font-bold flex items-center bg-[var(--primary-bg)]/25 text-[var(--black-900)]">
                    {(s === "checking" || isVerifying) && <Spinner />}
                    {s === "checking"
                      ? t("consent.status.checking", {
                          defaultValue: "Checking...",
                        })
                      : s === "error"
                      ? t("consent.status.error", { defaultValue: "Error" })
                      : isVerifying
                      ? t("consent.status.verifying", {
                          defaultValue: "Verifying...",
                        })
                      : t("consent.in_progress", {
                          defaultValue: "In Progress",
                        })}
                  </span>
                </div>

                {/* Checking State */}
                {s === "checking" && (
                  <div className="px-3.5 py-2.5 border-t border-[var(--neutral-300)] flex items-center text-[11px] text-[var(--text-muted)]">
                    <Spinner />
                    <span>
                      {t("consent.actions.checking_message", {
                        defaultValue:
                          "Checking authorization for {{toolName}}...",
                        toolName: toolTitle,
                      })}
                    </span>
                  </div>
                )}

                {/* Error State */}
                {s === "error" && (
                  <div className="px-3.5 py-2.5 border-t border-[var(--neutral-300)] flex items-center justify-between gap-2">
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

                {/* Single Unified Authorization Action: Proceed -> Verify -> Loader */}
                {(isNeedsConsent || isPopupOpen || isVerifying) && (
                  <div className="px-3.5 py-3 flex gap-3 border-t border-[var(--neutral-300)]">
                    <div
                      aria-hidden="true"
                      className="w-[26px] h-[26px] rounded-full flex items-center justify-center shrink-0 text-[var(--white-100)] bg-[var(--success-tint)]"
                    >
                      <FiLock size={12} />
                    </div>

                    <div className="flex-1 flex flex-col gap-1.5 min-w-0">
                      <div className="flex flex-wrap items-center justify-between gap-1.5">
                        <span className="text-[10px] font-extrabold tracking-wider text-[var(--maroon-primary)] uppercase">
                          {isVerifying
                            ? t("consent.step.verifying_badge", {
                                defaultValue: "VERIFYING ACCESS",
                              })
                            : isPopupOpen
                            ? t("consent.step.verify_badge", {
                                defaultValue: "AWAITING CONFIRMATION",
                              })
                            : t("consent.step.auth_badge", {
                                defaultValue: "ACTION REQUIRED",
                              })}
                        </span>

                        <span className="px-2 py-0.5 rounded-full bg-[var(--neutral-200)] text-[var(--text-muted)] text-[10px] font-semibold border border-dashed border-[var(--neutral-400)]">
                          {t("consent.step_not_completed", {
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
                          : t("consent.step1.desc", {
                              defaultValue:
                                "Opens a popup window. Confirm there, then close it to continue.",
                            })}
                      </div>

                      {verifyFailed && (
                        <p className="text-[11px] text-[var(--danger-default)] font-semibold">
                          {t("consent.actions.needs_notice", {
                            defaultValue:
                              "Authorization not detected yet. Please proceed to consent in the popup window and try again.",
                          })}
                        </p>
                      )}

                      {/* 1. Initial state: show Proceed to Consent button */}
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
                        <button
                          type="button"
                          onClick={() => handleVerifyClick(i)}
                          className="self-start mt-0.5 text-[10px] px-3.5 py-2 rounded-[5px] font-extrabold text-[var(--white-100)] bg-[var(--success-default)] cursor-pointer"
                        >
                          {t("consent.actions.verify_consent_btn", {
                            defaultValue: "Verify Consent",
                          })}
                        </button>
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
                {ICON[s]}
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
                {(s === "checking" || s === "verify") && <Spinner />}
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
      </div>
    </div>
  );
};

export default ChatConsentFlow;