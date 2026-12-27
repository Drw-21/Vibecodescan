import { useDeferredValue, useEffect, useState } from "react";

/** A search box value that settles before it is sent, so typing does not flood the server. */
export function useSearch(delay = 250) {
  const [text, setText] = useState("");
  const [settled, setSettled] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setSettled(text.trim()), delay);
    return () => clearTimeout(timer);
  }, [text, delay]);
  return { text, setText, search: useDeferredValue(settled) };
}
