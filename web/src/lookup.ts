// Where a typed question goes: a section number opens the section, a bill with its year opens the bill, anything
// else searches. Shared by the header's quick find and the front page's box.
import { ordinal } from "./format.ts";

// "28-2153", "§ 13-3601.01", "A.R.S. 41-1001"
const SECTION = /^(?:a\.?r\.?s\.?\s*)?(?:§\s*)?(\d{1,2}-\d{1,5}[a-z]?\d*(?:\.\d{1,3})*)$/i;
// "HB 2001 2023", "SB1070, 2010", "hcr 2001 (2024)": a bill's kind and number, then the year it was introduced
const BILL = /^(HB|SB|HCR|SCR|HJR|SJR|HCM|SCM|HM|SM|HR|SR)\s*(\d{1,4})[\s,(]+(\d{4})\)?$/i;

/** The regular session that sat in a year: the 1st Legislature's two in 1912 and 1913, then the nth's 1st regular
 * session in 1911 + 2n and its 2nd a year later. Null before statehood. */
export function regularSessionSlug(year: number): string | null {
  if (!Number.isInteger(year) || year < 1912) return null;
  const n = year <= 1913 ? 1 : Math.floor((year - 1911) / 2);
  const which = year <= 1913 ? (year === 1912 ? "1st" : "2nd") : (year - 1911) % 2 === 0 ? "1st" : "2nd";
  return `${ordinal(n)}-legislature-${which}-regular-session`;
}

/** The page a typed question opens, or null for nothing typed. */
export function lookupPath(text: string): string | null {
  const t = text.trim();
  if (!t) return null;
  const section = SECTION.exec(t);
  if (section) return `/ars/${encodeURIComponent(section[1])}`;
  const bill = BILL.exec(t);
  const slug = bill && regularSessionSlug(Number(bill[3]));
  if (bill && slug) return `/bills/${encodeURIComponent(slug)}/${bill[1].toUpperCase()}${Number(bill[2])}`;
  return `/search?q=${encodeURIComponent(t)}`;
}
