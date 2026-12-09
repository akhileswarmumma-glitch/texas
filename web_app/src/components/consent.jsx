import { useEffect, useState, useRef, useMemo } from "react";
import { FaUser } from "react-icons/fa";
import { FiLogOut } from "react-icons/fi";
import { useTranslation } from "react-i18next";
import TexasLogo from "../assets/texas-logo.png";
import Designer from "../assets/designer3.png";
import { Dropdown } from "./dropDown.jsx";
import { useUser } from "../context/UserContext.jsx";

/* ------------------------------------------------------------------ */
/* TOOLS + API                                                         */
/* ------------------------------------------------------------------ */
const TOOLS = [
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

const apiBase = (import.meta.env.VITE_API_BASE || "").replace(/\/+$|\/+$/, "");
// const CONSENT_API = `${apiBase || ''}/api/consent/verify`
const CONSENT_API = "http://127.0.0.1:8000/get_consent";

// Optional: set your Foundry project endpoint (e.g. import.meta.env.VITE_PROJECT_ENDPOINT)
// so popup.location.href can detect `${projectEndpoint}/consent/done` directly when same-origin
const PROJECT_ENDPOINT = (import.meta.env.VITE_PROJECT_ENDPOINT || "").replace(
  /\/+$/,
  ""
);

const POPUP_TIMEOUT_MS = 1 * 60 * 1000; // 5-minute timeout per Microsoft Foundry guide

const ICON = {
  pending: "-",
  checking: "..",
  needs: "!",
  popup: "..",
  verify: "..",
  ok: "✓",
  error: "!",
};

/* ------------------------------------------------------------------ */
/* STYLE HELPERS                                                       */
/* ------------------------------------------------------------------ */
const iconBase =
  "flex shrink-0 items-center justify-center h-[40px] w-[40px] rounded-full border-[2px] font-bold text-[length:var(--body-m-size)]";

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
    className="inline-block h-[14px] w-[14px] mr-2 align-[-2px] rounded-full border-2 border-[var(--primary-lighter)] border-r-transparent animate-spin"
  />
);

/* ------------------------------------------------------------------ */
/* COMPONENT                                                           */
/* ------------------------------------------------------------------ */
const ConsentPage = ({ onComplete }) => {
  const { t, i18n } = useTranslation();
  const selectedLanguage = (i18n.resolvedLanguage || i18n.language || "en")
    .split("-")[0]
    .toLowerCase();

  const [status, setStatus] = useState(
    TOOLS.map((_, i) => (i === 0 ? "checking" : "pending"))
  );
  const [links, setLinks] = useState(TOOLS.map(() => ""));
  const [cur, setCur] = useState(0);
  const [verifyFailed, setVerifyFailed] = useState(false);
  const [showProfile, setShowProfile] = useState(false);

  const hasRun = useRef(false);
  const activePopupCleanupRef = useRef(null);
  const inFlightToolRef = useRef(null); // Single-flight guard to prevent duplicate windows

  const { userInfo, userEmail, handleLogout } = useUser();
  const totalServices = TOOLS.length;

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

  // One API call for one tool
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

    for (let i = start; i < TOOLS.length; i++) {
      const isVerify = afterConsent && i === start;

      setCur(i);
      setToolStatus(i, isVerify ? "verify" : "checking");

      try {
        const data = await verifyTool(TOOLS[i].toolId, TOOLS[i].toolName);

        if (data.consent_required) {
          setToolLink(i, data.consent_link || "");
          if (isVerify) {
            setVerifyFailed(true);
          }
          // Return to Step 1 ("needs") so Provide Consent button reappears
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

    if (typeof onComplete === "function") {
      onComplete();
    }
  };

  // Opens an app-controlled popup window and watches for /consent/done or close (per Foundry guide)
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

      // Local browser check every 300ms (no backend API calls inside this loop)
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
          // Expected while on cross-origin Entra / Azure consent pages before redirect
        }
      }, 300);

      // 5-minute safety timeout so abandoned windows don't hang forever
      const timeoutId = window.setTimeout(() => {
        finish("timeout");
      }, POPUP_TIMEOUT_MS);
    });
  };

  // Step 1 handler: Launches popup with single-flight guard and handles outcome
  const handleStep1Click = async (index) => {
    const link = links[index];
    const toolKey = TOOLS[index].key;

    // Guard against duplicate popup windows for the same tool
    if (!link || inFlightToolRef.current === toolKey) return;

    inFlightToolRef.current = toolKey;
    setVerifyFailed(false);
    setToolStatus(index, "popup");

    const consentDoneUrl = PROJECT_ENDPOINT
      ? `${PROJECT_ENDPOINT}/consent/done`
      : "";

    try {
      const outcome = await openConsentPopup(link, consentDoneUrl);

      if (outcome === "completed") {
        // Popup reached /consent/done and auto-closed -> verify with backend and continue
        await runChecks(index, true);
      } else if (outcome === "closed") {
        // User closed the popup manually: verify once in case they finished consenting
        // before closing; if not consented, runChecks automatically resets to Step 1
        await runChecks(index, true);
      } else {
        // "cancelled" (popup blocked) or "timeout" -> do not auto-retry; show Provide Consent again
        setVerifyFailed(true);
        setToolStatus(index, "needs");
      }
    } finally {
      inFlightToolRef.current = null;
    }
  };

  // Step 2 handler: Manual fallback verification if user returns without closing the popup
  const handleStep2Click = (index) => {
    if (activePopupCleanupRef.current) {
      activePopupCleanupRef.current();
    }
    runChecks(index, true);
  };

  useEffect(() => {
    if (hasRun.current) return;
    hasRun.current = true;
    runChecks();
  }, []);

  const initials = useMemo(() => {
    if (!userInfo) return "";
    const parts = userInfo.trim().split(/\s+/);
    const first = parts[0] ? parts[0][0] : "";
    const second = parts[1] ? parts[1][0] : "";
    return `${first}${second}`.toUpperCase();
  }, [userInfo]);

  const completedServicesCount = status.filter((s) => s === "ok").length;

  return (
    <div className="flex w-full min-h-screen">
      {/* LEFT PANEL */}
      <div
        className="hidden p-[5%] lg:flex flex-[1] flex-col text-[var(--white-100)]"
        style={{
          background: `linear-gradient(var(--success-tint), rgba(0,0,0,0.75)), url('${Designer}')`,
          backgroundSize: "cover",
          backgroundPosition: "center",
          backgroundRepeat: "no-repeat",
          backgroundColor: "var(--black-900)",
        }}
      >
        <div className="flex h-[60px] font-extrabold">
          <img src={TexasLogo} alt="" />
        </div>

        <div className="mt-[10%]">
          <h2 className="font-black text-xl mb-5">{t("consent.hero_title")}</h2>
          <p className="mt-5 text-[var(--neutral-200)] max-w-[500px] text-xl leading-8">
            {t("consent.hero_subtitle")}
          </p>
          <div className="text-xs text-[var(--white-100)]/50 mt-[10%]">
            {t("login.copyright", { year: new Date().getFullYear() })}
          </div>
        </div>
      </div>

      {/* RIGHT PANEL */}
      <div className="relative flex flex-1 items-center justify-center bg-[var(--main-bg)] px-4 py-16">
        <div className="absolute top-5 right-6 z-10 flex items-center gap-3">
          <Dropdown
            ariaLabel={t("header.select_language")}
            value={selectedLanguage}
            onChange={(lang) => {
              void i18n.changeLanguage(lang);
            }}
            options={[
              { value: "en", label: "English" },
              { value: "es", label: "Español" },
            ]}
          />
          <div className="relative">
            <button
              type="button"
              onClick={() => setShowProfile((prev) => !prev)}
              className="w-10 h-10 cursor-pointer rounded-full border border-[var(--primary-bg)] bg-[var(--primary-bg)] text-[var(--black-950)] font-bold grid place-items-center text-xs"
              aria-label={t("consent.user_menu")}
              aria-expanded={showProfile}
            >
              {initials || <FaUser />}
            </button>

            {showProfile && (
              <div className="absolute right-0 top-12 min-w-[140px] overflow-hidden rounded-xl border border-[var(--neutral-300)] bg-[var(--white-100)] shadow-lg z-50">
                <div className="border-b border-[var(--neutral-200)] px-4 py-3">
                  <p className="truncate text-sm font-semibold text-[var(--black-900)]">
                    {userInfo || t("consent.roadie_name")}
                  </p>
                  <p className="truncate text-xs text-[var(--text-muted)]">
                    {userEmail || ""}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={handleLogout}
                  className="w-full flex items-center justify-center gap-3 px-4 py-3 text-sm text-[var(--text-body)] hover:bg-[var(--neutral-200)] cursor-pointer"
                >
                  <FiLogOut size={16} /> {t("header.logout")}
                </button>
              </div>
            )}
          </div>
        </div>

        {/* MAIN CARD */}
        <div className="w-[90%] max-w-[540px] bg-[var(--white-100)] rounded-[22px] p-8 shadow-[0_10px_30px_rgba(0,0,0,0.12)]">
          <div>
            <h3 className="text-[var(--primary-lighter)]">
              {t("consent.card_title")}
            </h3>
            <p className="mt-1 text-[length:var(--body-xs-size)] text-[var(--text-muted)]">
              {t("consent.services_progress", {
                defaultValue: "{{done}} of {{total}} services completed",
                done: completedServicesCount,
                total: totalServices,
              })}
            </p>
          </div>

          {/* 2-Segment Service Progress Bar */}
          <div className="flex gap-[6px] my-[14px]">
            {TOOLS.map((tItem, i) => {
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
                  className={`flex-1 h-[6px] rounded-[3px] border transition-colors ${cls}`}
                />
              );
            })}
          </div>

          {/* Tool Rows */}
          <div className="flex flex-col gap-3 mt-4">
            {TOOLS.map((tItem, i) => {
              const s = status[i];
              const isActive = i === cur && s !== "ok";
              const toolTitle = t(`consent.tools.${tItem.key}.name`);
              const toolDesc = t(`consent.tools.${tItem.key}.desc`);

              const step1Done = s === "popup" || s === "verify" || s === "ok";
              const step2Done = s === "ok";
              const step1Live = s === "needs";
              const step2Live = s === "popup";
              const step2Verifying = s === "verify";

              if (isActive) {
                return (
                  <div
                    key={tItem.key}
                    className="rounded-[14px] overflow-hidden bg-[var(--white-100)] border-2 border-[var(--primary-lighter)]"
                  >
                    {/* Active Tool Header */}
                    <div className="px-4 py-3 bg-[var(--main-bg)] flex items-start justify-between gap-3">
                      <div className="flex flex-col gap-0.5 min-w-0">
                        <span className="text-[length:var(--body-xs-size)] font-extrabold uppercase tracking-wider text-[var(--text-muted)]">
                          {t("consent.service_label", {
                            defaultValue: "SERVICE {{current}} OF {{total}}",
                            current: i + 1,
                            total: totalServices,
                          })}
                        </span>
                        <div className="text-[length:var(--body-s-size)] font-bold text-[var(--black-900)] leading-tight">
                          {toolTitle}
                        </div>
                        <div className="text-[length:var(--body-xs-size)] leading-snug text-[var(--text-muted)]">
                          {toolDesc}
                        </div>
                      </div>

                      <span className="shrink-0 px-2.5 py-1 rounded-full text-[length:var(--body-xs-size)] font-bold flex items-center bg-[var(--primary-bg)]/25 text-[var(--black-900)]">
                        {(s === "checking" || step2Verifying) && <Spinner />}
                        {s === "checking"
                          ? t("consent.status.checking")
                          : s === "error"
                          ? t("consent.status.error")
                          : t("consent.in_progress")}
                      </span>
                    </div>

                    {/* Checking State */}
                    {s === "checking" && (
                      <div className="px-4 py-3 border-t border-[var(--neutral-300)] flex items-center text-[length:var(--body-xs-size)] text-[var(--text-muted)]">
                        <Spinner />
                        <span>
                          {t("consent.actions.checking_message", {
                            toolName: toolTitle,
                          })}
                        </span>
                      </div>
                    )}

                    {/* Error State */}
                    {s === "error" && (
                      <div className="px-4 py-3 border-t border-[var(--neutral-300)] flex items-center justify-between gap-3">
                        <span className="text-[length:var(--body-xs-size)] text-[var(--danger-default)] font-semibold">
                          {t("consent.actions.error_message", {
                            toolName: toolTitle,
                          })}
                        </span>
                        <button
                          type="button"
                          onClick={() => runChecks(i)}
                          className="text-[10px] px-3 py-2 rounded-[5px] font-extrabold text-[var(--white-100)] bg-[var(--tertiary-shade)] cursor-pointer shrink-0"
                        >
                          {t("consent.actions.retry_btn")}
                        </button>
                      </div>
                    )}

                    {/* Step 1 & Step 2 */}
                    {(s === "needs" || s === "popup" || s === "verify") && (
                      <>
                        {/* STEP 1 · AUTHORIZE */}
                        <div className="px-4 py-3.5 flex gap-3.5 border-t border-[var(--neutral-300)]">
                          <div
                            className={`w-[28px] h-[28px] rounded-full flex items-center justify-center font-bold text-[length:var(--body-xs-size)] shrink-0 text-[var(--white-100)] ${
                              step1Done
                                ? "bg-[var(--success-default)]"
                                : "bg-[var(--maroon-primary)]"
                            }`}
                          >
                            {step1Done ? "✓" : "1"}
                          </div>

                          <div className="flex-1 flex flex-col gap-1 min-w-0">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span className="text-[length:var(--body-xs-size)] font-extrabold tracking-wider text-[var(--maroon-primary)] uppercase">
                                {t("consent.step1.badge", {
                                  defaultValue: "STEP 1 · AUTHORIZE",
                                })}
                              </span>

                              {step1Done ? (
                                <span className="px-2.5 py-0.5 rounded-full bg-[var(--success-default)]/15 text-[var(--success-default)] text-[length:var(--body-xs-size)] font-bold">
                                  ✓{" "}
                                  {t("consent.step_completed", {
                                    defaultValue: "Completed",
                                  })}
                                </span>
                              ) : (
                                <span className="px-2.5 py-0.5 rounded-full bg-[var(--neutral-200)] text-[var(--text-muted)] text-[length:var(--body-xs-size)] font-semibold border border-dashed border-[var(--neutral-400)]">
                                  {t("consent.step_not_completed", {
                                    defaultValue: "Not completed",
                                  })}
                                </span>
                              )}
                            </div>

                            <div className="text-[length:var(--body-s-size)] font-bold text-[var(--black-900)]">
                              {t("consent.step1.title", {
                                defaultValue: "Sign in and allow access",
                              })}
                            </div>

                            <div className="text-[length:var(--body-xs-size)] text-[var(--text-muted)] leading-snug">
                              {t("consent.step1.desc", {
                                defaultValue:
                                  "Opens a popup window. Confirm there, then close it to continue.",
                              })}
                            </div>

                            {step1Live && (
                              <button
                                type="button"
                                onClick={() => handleStep1Click(i)}
                                disabled={!links[i]}
                                className="self-start mt-1.5 text-[10px] px-4 py-2.5 rounded-[5px] font-extrabold text-[var(--white-100)] bg-[var(--tertiary-shade)] cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                              >
                                {t("consent.actions.provide_consent_btn", {
                                  toolName: toolTitle,
                                })}{" "}
                                ↗
                              </button>
                            )}
                          </div>
                        </div>

                        {/* STEP 2 · VERIFY */}
                        <div
                          className={`px-4 py-3.5 flex gap-3.5 border-t border-[var(--neutral-300)] transition-opacity ${
                            step2Live || step2Verifying
                              ? "opacity-100"
                              : "opacity-55"
                          }`}
                        >
                          <div
                            className={`w-[28px] h-[28px] rounded-full flex items-center justify-center font-bold text-[length:var(--body-xs-size)] shrink-0 text-[var(--white-100)] ${
                              step2Done
                                ? "bg-[var(--success-default)]"
                                : step2Live || step2Verifying
                                ? "bg-[var(--maroon-primary)]"
                                : "bg-[var(--neutral-400)]"
                            }`}
                          >
                            {step2Done ? "✓" : "2"}
                          </div>

                          <div className="flex-1 flex flex-col gap-1 min-w-0">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span className="text-[length:var(--body-xs-size)] font-extrabold tracking-wider text-[var(--maroon-primary)] uppercase">
                                {t("consent.step2.badge", {
                                  defaultValue: "STEP 2 · Verify",
                                })}
                              </span>

                              <span className="px-2.5 py-0.5 rounded-full bg-[var(--neutral-200)] text-[var(--text-muted)] text-[length:var(--body-xs-size)] font-semibold border border-dashed border-[var(--neutral-400)]">
                                {t("consent.step_not_completed", {
                                  defaultValue: "Not completed",
                                })}
                              </span>
                            </div>

                            <div className="text-[length:var(--body-s-size)] font-bold text-[var(--black-900)]">
                              {t("consent.step2.title", {
                                defaultValue: "Give Roadie Ranger your consent",
                              })}
                            </div>

                            {verifyFailed && (
                              <p className="text-[length:var(--body-xs-size)] text-[var(--danger-default)] font-semibold">
                                {t("consent.actions.needs_notice")}
                              </p>
                            )}

                            {step2Live && (
                              <button
                                type="button"
                                onClick={() => handleStep2Click(i)}
                                className="self-start mt-1.5 text-[10px] px-4 py-2.5 rounded-[5px] font-extrabold text-[var(--white-100)] bg-[var(--success-default)] cursor-pointer"
                              >
                                {t("consent.actions.verify_consent_btn")}
                              </button>
                            )}

                            {step2Verifying && (
                              <div className="flex items-center mt-1 text-[length:var(--body-xs-size)] text-[var(--text-muted)]">
                                <Spinner />
                                <span>
                                  {t("consent.actions.verifying_message", {
                                    toolName: toolTitle,
                                  })}
                                </span>
                              </div>
                            )}
                          </div>
                        </div>
                      </>
                    )}
                  </div>
                );
              }

              // Compact row for completed ("ok") or upcoming ("pending") tools
              return (
                <div
                  key={tItem.key}
                  className="flex items-center gap-3 rounded-[10px] bg-[var(--white-100)] px-3 py-[10px] border border-[var(--neutral-300)]"
                >
                  <div
                    className={`${iconBase} ${iconStyle(s)}`}
                    aria-hidden="true"
                  >
                    {ICON[s]}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="text-[length:var(--body-s-size)] font-bold text-[var(--black-900)] leading-tight">
                      {toolTitle}
                    </div>
                    <div className="text-[length:var(--body-xs-size)] leading-snug text-[var(--text-muted)]">
                      {toolDesc}
                    </div>
                  </div>
                  <div className="ml-auto max-w-[170px] text-right text-[length:var(--body-xs-size)] leading-snug text-[var(--text-muted)]">
                    {(s === "checking" || s === "verify") && <Spinner />}
                    {s === "ok" ? (
                      <span className="px-2.5 py-0.5 rounded-full bg-[var(--success-default)]/15 text-[var(--success-default)] text-[length:var(--body-xs-size)] font-bold">
                        ✓{" "}
                        {t("consent.step_completed", {
                          defaultValue: "Completed",
                        })}
                      </span>
                    ) : (
                      t(`consent.status.${s}`)
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
};

export default ConsentPage;