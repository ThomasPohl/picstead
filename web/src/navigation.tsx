import type { JSX } from "preact";
import { ADMIN } from "./admin-page";
import { ALBUMS } from "./albums-page";
import type { Overview } from "./api";
import { CAMERAS } from "./cameras-page";
import { CLEANUP } from "./cleanup";
import { DATE_CONFLICTS } from "./date-conflicts";
import { IMPORT } from "./import-text";
import { Album, Book, Camera, Chart, Collections, Heart, Home, Lock, Person, Photos, Pin, Search, Tasks, Video } from "./icons";
import { isMap, mapAddress } from "./map-page";
import { METERS } from "./meters-page";
import { PLACES } from "./places-page";
import { ACCOUNT } from "./page-header";
import { PEOPLE, facesIn } from "./people-page";
import { reviewOf } from "./review-page";
import { EMPTY, criteriaOf, searchAddress } from "./search";
import { SORTING } from "./sorting-page";
import { YEARBOOK } from "./yearbook-page";
import { t } from "./i18n";

export const COLLECTIONS = "#collections";
export const TASKS = "#tasks";

export type Section = "photos" | "collections" | "search" | "tasks" | "account";

/** Which part of the navigation an address belongs to */
export function sectionOf(page: string): Section {
  const criteria = criteriaOf(page);
  if (criteria) return criteria.album || criteria.person ? "collections" : "search";
  if ([COLLECTIONS, ALBUMS, PEOPLE, PLACES, CAMERAS, METERS, YEARBOOK].includes(page) || isMap(page) || facesIn(page)) return "collections";
  if ([TASKS, SORTING, IMPORT, DATE_CONFLICTS].includes(page) || page.split("?")[0] === CLEANUP || reviewOf(page)) return "tasks";
  if (page === ACCOUNT || page === ADMIN) return "account";
  return "photos";
}

export interface Collection {
  name: string;
  address: string;
  icon: JSX.Element;
}

/** Everything that groups photos. A new kind of collection only needs an entry here. */
export function collections({ areas, faces, meters, edits }: Overview): Collection[] {
  const own = areas.length > 1 ? areas.filter(({ others }) => !others.length) : [];
  return [
    { name: t("Albums"), address: ALBUMS, icon: <Album /> },
    ...(faces ? [{ name: t("People"), address: PEOPLE, icon: <Person /> }] : []),
    { name: t("Map"), address: mapAddress(), icon: <Pin /> },
    { name: t("My places"), address: PLACES, icon: <Home /> },
    {
      name: t("Favorites"),
      address: searchAddress({ ...EMPTY, q: t("Favorites") }),
      icon: <Heart filled={false} />,
    },
    { name: t("Videos"), address: searchAddress({ ...EMPTY, media: "video" }), icon: <Video /> },
    ...own.map(({ id, name }) => ({
      name,
      address: searchAddress({ ...EMPTY, area: id }),
      icon: <Lock />,
    })),
    { name: t("Review of the year"), address: YEARBOOK, icon: <Book /> },
    ...(meters ? [{ name: t("Meters"), address: METERS, icon: <Chart /> }] : []),
    // Only for assigning them to people
    ...(edits ? [{ name: t("Cameras"), address: CAMERAS, icon: <Camera /> }] : []),
  ];
}

interface Props {
  page: string;
  overview: Overview;
  /** Number of kinds of tasks that wait */
  waiting: number;
}

/** Tabs at the bottom of phones, a column at the left of wide screens */
export function Navigation({ page, overview, waiting }: Props) {
  const section = sectionOf(page);
  const link = (name: string, address: string, icon: JSX.Element, own: Section, count = 0) => (
    <a
      href={address}
      class={own === "account" ? "wide" : undefined}
      aria-current={own !== section ? undefined : page === address ? "page" : "true"}
    >
      <span>
        {icon}
        {count > 0 && (
          <b>
            {count}
            <span class="hidden"> {t("open")}</span>
          </b>
        )}
      </span>
      {name}
    </a>
  );
  return (
    <nav class="sections" aria-label={t("Parts of the app")}>
      <p class="wide">
        <img src="/icon.svg" alt="" width="32" height="32" />
        Picstead
      </p>
      {link(t("Photos"), "#", <Photos />, "photos")}
      {link(t("Collections"), COLLECTIONS, <Collections />, "collections")}
      <ul class="wide">
        {collections(overview).map(({ name, address, icon }) => (
          <li key={address}>
            <a href={address} aria-current={page === address ? "page" : undefined}>
              <span>{icon}</span>
              {name}
            </a>
          </li>
        ))}
      </ul>
      {link(t("Search"), searchAddress(), <Search />, "search")}
      {overview.edits && link(t("Tasks"), TASKS, <Tasks />, "tasks", waiting)}
      {link(t("Account"), ACCOUNT, <Person />, "account")}
    </nav>
  );
}
