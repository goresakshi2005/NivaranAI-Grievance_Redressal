import en from "./en.json";
import hi from "./hi.json";
import mr from "./mr.json";

export type Language = "en" | "hi" | "mr";
export type Strings = typeof en;

export const LANGUAGES: { code: Language; name: string }[] = [
  { code: "mr", name: "मराठी" },
  { code: "hi", name: "हिंदी" },
  { code: "en", name: "English" },
];

export const strings: Record<Language, Strings> = { en, hi, mr };
