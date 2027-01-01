import type { ComponentChildren } from "preact";
import { Back } from "./icons";

export const ACCOUNT = "#konto";

interface Props {
  title: ComponentChildren;
  /** Where the page belongs: address and name. Pages of the navigation have none. */
  back?: [address: string, name: string];
  children?: ComponentChildren;
}

/** The top of every page, with the way back at the left */
export function PageHeader({ title, back, children }: Props) {
  return (
    <header class="top">
      {back && (
        <a class="button round" href={back[0]} aria-label={`Zurück zu ${back[1]}`}>
          <Back />
        </a>
      )}
      <h1>{title}</h1>
      {children}
    </header>
  );
}

/** The way to the account on phones. On wide screens it is in the navigation. */
export function AccountLink({ user }: { user: string }) {
  return (
    <a class="button round account" href={ACCOUNT} aria-label="Konto">
      {[...user][0]?.toUpperCase()}
    </a>
  );
}
