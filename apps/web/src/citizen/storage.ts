// Citizen id and language are remembered in localStorage (spec 12.1). Storage can be blocked, so never throw.
import type { Language } from "../shared/i18n";

const LANGUAGE = "nivaran.language";
const CITIZEN = "nivaran.citizen_id";

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string | null) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    /* works for this visit only */
  }
}

export const storage = {
  language(): Language | null {
    const v = read(LANGUAGE);
    return v === "en" || v === "hi" || v === "mr" ? v : null;
  },
  setLanguage: (v: Language) => write(LANGUAGE, v),
  citizenId: () => read(CITIZEN),
  setCitizenId: (v: string | null) => write(CITIZEN, v),
};
