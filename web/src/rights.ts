import { createContext } from "preact";

/** Whether this account may put photos into the trash. The service checks it as well. */
export const MayDelete = createContext(true);
