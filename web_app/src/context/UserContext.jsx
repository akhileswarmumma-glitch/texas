import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

const UserContext = createContext(null);

export const UserProvider = ({ children, isAuthenticated }) => {
  const [userInfo, setUserInfo] = useState(() => sessionStorage.getItem("userInfo") || "");
  const [userEmail, setUserEmail] = useState(() => sessionStorage.getItem("userEmail") || "");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!isAuthenticated) return;

    let cancelled = false;

    const fetchUserDetails = async () => {
      setLoading(true);
      try {
        const apiBase = (import.meta.env.VITE_API_BASE || "").replace(/\/+$/, "");
        const response = await fetch(`${apiBase || ""}/get_user_details`, {
          method: "GET",
          credentials: "include",
        });
        if (!response.ok) return;

        const responseData = await response.json();
        const data = responseData.data || {};
        const name = data.name || "";
        const email = data.preferred_username || "";

        if (cancelled) return;
        if (name) sessionStorage.setItem("userInfo", name);
        if (email) sessionStorage.setItem("userEmail", email);
        setUserInfo(name);
        setUserEmail(email);
      } catch (error) {
        console.error("Failed to fetch user details:", error);
      } finally {
        if (!cancelled) setLoading(false);
      }
    };

    void fetchUserDetails();

    return () => {
      cancelled = true;
    };
  }, [isAuthenticated]);

  const handleLogout = useCallback(async () => {
    sessionStorage.removeItem("userInfo");
    sessionStorage.removeItem("userEmail");
    setUserInfo("");
    setUserEmail("");

    try {
      await fetch("/logout", { method: "POST", credentials: "include" });
    } finally {
      window.location.href = "/";
    }
  }, []);

  const value = useMemo(
    () => ({ userInfo, userEmail, loading, handleLogout }),
    [userInfo, userEmail, loading, handleLogout],
  );

  return <UserContext.Provider value={value}>{children}</UserContext.Provider>;
};

export const useUser = () => {
  const context = useContext(UserContext);
  if (!context) throw new Error("useUser must be used within UserProvider");
  return context;
};
