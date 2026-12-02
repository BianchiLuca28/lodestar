import { useState } from "react";

/** design §8: P4's value and P/L can be hidden; shown by default. */
export const HIDDEN_BUCKET = "P4";
const STORAGE_KEY = "lodestar.portafoglio.showP4";

/** The choice is per browser; storage may be missing (private window), so it falls back to shown. */
function read(): boolean {
  try {
    return localStorage.getItem(STORAGE_KEY) !== "false";
  } catch {
    return true;
  }
}

function write(shown: boolean): void {
  try {
    localStorage.setItem(STORAGE_KEY, String(shown));
  } catch {
    // not remembered: the toggle still works for this visit
  }
}

/** Whether P4's figures are shown, and a setter that remembers the choice. */
export function useShowP4(): [boolean, (shown: boolean) => void] {
  const [shown, setShown] = useState(read);
  return [
    shown,
    (next: boolean) => {
      setShown(next);
      write(next);
    },
  ];
}
