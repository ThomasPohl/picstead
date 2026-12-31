import { createContext } from "preact";
import { useContext, useEffect, useReducer } from "preact/hooks";
import { Edits } from "./edits";

export const EditsContext = createContext(new Edits());

/** The edits of all photos. Redraws the component when one changes. */
export function useEdits(): Edits {
  const edits = useContext(EditsContext);
  const [, redraw] = useReducer((count: number) => count + 1, 0);
  useEffect(() => edits.subscribe(() => redraw(null)), [edits]);
  return edits;
}
