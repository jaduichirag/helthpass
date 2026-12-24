import { useEffect, useState, useCallback } from "react";
import { api } from "./api";
import { onSynced } from "./offline";

export function useData(path) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const reload = useCallback(() => {
    if (!path) { setLoading(false); return; }
    setLoading(true);
    api.get(path)
      .then((d) => { setData(d); setError(""); })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [path]);
  useEffect(() => { reload(); }, [reload]);
  // Offline changes were just sent: show the server's version.
  useEffect(() => onSynced(reload), [reload]);
  return { data, loading, error, reload, setData };
}

// Public, non-secret server flags (e.g. whether the fixed demo OTP is active).
let configPromise = null;
export function usePublicConfig() {
  const [config, setConfig] = useState({ demo_otp: false });
  useEffect(() => {
    if (!configPromise) configPromise = api.get("/config").catch(() => ({ demo_otp: false }));
    configPromise.then(setConfig);
  }, []);
  return config;
}
