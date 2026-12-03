import TexasLogo from "../assets/texas-logo.png"
import { Dropdown } from "./dropDown.jsx";
import { useTranslation } from "react-i18next";

const LoginPage = () => {

    const { t, i18n } = useTranslation();
    const selectedLanguage = i18n.resolvedLanguage || "en";

    const handleLogin = () => {
        const apiBase = (import.meta.env.VITE_API_BASE || '').replace(/\/+$/, '');
        window.location.href = `${apiBase || ''}/login`;
    };


    return (
        <>
        <div className="flex w-full h-screen">
            <div
            className="hidden flex p-[5%] lg:flex flex-[1] flex-col text-white"
            style={{
                background:`linear-gradient(var(--success-tint), rgba(0,0,0,0.75)),url('${import.meta.env.VITE_DEFAULT_BG_IMAGE || "https://images.unsplash.com/photo-1544025162-d76694265947?q=80&w=1200"}')`,
                backgroundSize: "cover",
                backgroundPosition: "center"
            }}
            >
            <div className="flex h-[60px] font-extrabold">
                <img src={TexasLogo} alt="" />
            </div>

            <div className="mt-[10%]  tracking-tight">
                <h1 className="font-black text-4xl mb-5">
                    {t("login.hero_title")}
                </h1>
                <p className="mt-5 text-[var(--neutral-200)] max-w-[500px] text-xl leading-8">
                    {t("login.hero_subtitle")}
                </p>
                <div className="text-xs text-white/50 mt-[10%]">
                    {t("login.copyright", { year: 2026 })}
                </div>
            </div>
            </div>
            
            <div className="relative flex flex-1 bg-[#FDFBF7] items-center justify-center min-w-[340px] rounded-[16px] shadow-[0_10px_30px_rgba(0,0,0,0.06)]">
                <div className="absolute top-5 right-6 z-10">
                    <Dropdown
                        ariaLabel={t("header.select_language")}
                        value={selectedLanguage}
                        onChange={(lang) => i18n.changeLanguage(lang)}
                        options={[
                            { value: "en", label: "English" },
                            { value: "es", label: "Español" },
                        ]}
                    />
                </div>
                
                <div className="border-0 flex flex-col w-full max-w-[380px] p-[48px_36px] bg-white border border-[#F4EFE6] rounded-2xl  shadow-xl m-[10%] items-center">
                    <div className="flex justify-center items-center h-[64px] w-[64px] rounded-[50%] bg-[rgba(13,71,161,0.08)] text-[28px] m-[0_auto_24px_auto]">🔐</div>
                    <h5 className="text-xl text-[var(--success-tint)]">{t("login.card_title")}</h5>
                    <p className="pl-[2%] pt-[2%] m-[0px_0px_32px_0px] text-center text-[var(--text-muted)] text-sm leading-6">{t("login.card_subtitle")}</p>
                    <button onClick={handleLogin} className="w-full h-[50px] bg-[var(--tertiary-shade)] text-[var(--primary-contrast)] text-[15px] font-[700] border-none rounded-[8px] cursor-pointer">{t("login.login_button")}</button>
                    <p className="mt-4 text-center text-[11px] text-[var(--text-muted)]">{t("login.sso_notice")}</p>
                    <div className="mt-4 flex w-full items-center gap-3 text-[10px] text-[var(--text-muted)]">
                        <div className="h-px flex-1 bg-[var(--neutral-300)]" />
                        <span>OR</span>
                        <div className="h-px flex-1 bg-[var(--neutral-300)]" />
                    </div>
                    <a
                        href="https://sspr.txrh.com"
                        target="_blank"
                        rel="noopener noreferrer"
                        className="mt-3 flex h-[52px] w-full items-center justify-center gap-2 rounded-[8px] border-2 border-[var(--success-tint)] bg-white px-4 text-center text-[13px] font-semibold text-[var(--success-tint)] transition hover:bg-[rgba(13,71,161,0.04)]"
                    >
                        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                            <circle cx="12" cy="12" r="3" />
                            <path d="M14.5 9.5 19 5m-2.5 0H19v2.5M9.5 14.5 5 19m2.5 0H5v-2.5" />
                        </svg>
                        <span>{t("login.forgot_password")} <span className="underline underline-offset-2">{t("login.reset_password")}</span></span>
                    </a>
                    <p className="mt-3 text-center text-[11px] text-[var(--text-muted)]">{t("login.reset_notice")}</p>
                    
                </div>
            
            </div>
        </div>
        </>
    );
};

export default LoginPage;
