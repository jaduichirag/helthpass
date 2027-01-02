// The hospital's own setup (features on/off, what each role may do), for menus and buttons.
// The server enforces the same rules; this only hides what the user can't use.
import { useEffect, useState } from "react";
import { api } from "./api";
import { useAuth } from "./auth";

export const STAFF = ["hospital_admin", "doctor", "nurse", "receptionist"];
// Until the setup has loaded: what every hospital could do before setup existed.
const BEFORE = {
  hospital_admin: ["queue.manage", "patients.register", "records.vitals", "billing.make", "billing.refund", "prices.edit", "beds.manage", "records.approve"],
  doctor: ["queue.manage", "patients.register", "records.vitals", "beds.manage", "records.approve"],
  nurse: ["queue.manage", "patients.register", "records.vitals", "beds.manage"],
  receptionist: ["queue.manage", "patients.register", "billing.make", "beds.manage"],
};
let cache = null, owner = null, promise = null;
const subs = new Set();
const emit = () => subs.forEach((f) => f(cache));

export function loadSetup(uid, force) {
  if (owner !== uid) { cache = null; promise = null; owner = uid; }
  if (!promise || force) {
    promise = api.get("/hospitals/setup").then((d) => { if (owner === uid) { cache = d; emit(); } return d; })
      .catch(() => { promise = null; return null; });
  }
  return promise;
}
export function setSetup(d) { cache = d; emit(); }

export function useSetup() {
  const { session } = useAuth();
  const role = session?.role, uid = session?.user_id;
  const [s, setS] = useState(owner === uid ? cache : null);
  useEffect(() => {
    if (!STAFF.includes(role)) return undefined;
    subs.add(setS);
    if (owner === uid && cache) setS(cache);
    loadSetup(uid);
    return () => subs.delete(setS);
  }, [role, uid]);
  const has = (f) => !s || s.features?.[f] !== false;
  const can = (p) => (s ? s.mine.includes(p) : (BEFORE[role] || []).includes(p));
  return { setup: s, has, can, role };
}
