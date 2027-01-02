import { createContext } from "preact";

/** Whether this account may change anything about photos. The service checks it as well. */
export const MayChange = createContext(true);

/** Whether this account may put photos into the trash. Never without `MayChange` */
export const MayDelete = createContext(true);
