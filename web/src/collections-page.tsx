import { useEffect, useLayoutEffect, useState } from "preact/hooks";
import { ALBUMS } from "./albums-page";
import { type Album, ApiError, type Overview, type PeopleResult, type Trip, api } from "./api";
import { useEdits } from "./edits-hook";
import { count, localDate, number } from "./format";
import { collections } from "./navigation";
import { AccountLink, PageHeader } from "./page-header";
import { FaceTile, PEOPLE } from "./people-page";
import { EMPTY, searchAddress } from "./search";
import { tripName } from "./trip-names";
import { useTiles } from "./tiles-hook";
import { t } from "./i18n";

/** How many fit into a strip. The rest is on the page of its own. */
const IN_STRIP = 12;

interface Props {
  overview: Overview;
  onError: (error: unknown) => void;
}

/** One place for everything that groups photos */
export function CollectionsPage({ overview, onError }: Props) {
  const edits = useEdits();
  const { collectionVersion } = edits;
  const run = overview.run?.id;
  const { faces, edits: mayChange } = overview;
  const [albums, setAlbums] = useState<{ run: string; albums: Album[] } | null>(null);
  const [people, setPeople] = useState<PeopleResult["people"]>([]);
  const [trips, setTrips] = useState<Trip[]>([]);
  useLayoutEffect(() => window.scrollTo(0, 0), []);

  useEffect(() => {
    if (run === undefined) return;
    let current = true;
    // Each part also works without the others, so only the end of the session matters.
    const load = <T,>(request: Promise<T>, show: (found: T) => void) =>
      void request.then(
        (found) => current && show(found),
        (error) => {
          if (current && error instanceof ApiError && error.status === 401) onError(error);
        },
      );
    load(api.albums(), setAlbums);
    // They are only suggestions for new albums.
    if (mayChange) load(api.trips(localDate()), (found) => setTrips(found.trips));
    if (faces) load(api.people(), (found) => setPeople(found.people));
    return () => {
      current = false;
    };
  }, [run, faces, mayChange, collectionVersion, onError]);

  const shown = albums?.albums.slice(0, IN_STRIP) ?? [];
  const [trip] = trips;
  const tiles = useTiles(albums?.run, [
    ...(trip?.covers.slice(0, 1) ?? []),
    ...shown.flatMap(({ cover }) => cover ?? []),
  ]);
  const picture = (photo: string | null | undefined) => {
    const url = tiles.get(photo ?? "");
    const { rotation } = edits.get(photo ?? "");
    return <span>{url && <img src={url} alt="" style={{ transform: `rotate(${rotation}deg)` }} />}</span>;
  };

  return (
    <main class="photos collections">
      <PageHeader title={t("Collections")}>
        <AccountLink user={overview.user} />
      </PageHeader>
      {trip && (
        <a class="hint" href={ALBUMS}>
          {picture(trip.covers[0])}
          <b>
            {trips.length > 1
              ? t("Trips and outings detected")
              : trip.first === trip.last
                ? t("Outing detected")
                : t("Trip detected")}
            <small>{tripName(trip)}{trips.length > 1 && t(" and more")}</small>
          </b>
          <span class="button">{t("View")}</span>
        </a>
      )}
      {shown.length > 0 && (
        <section>
          <StripTitle name={t("Albums")} address={ALBUMS} />
          <ul class="strip">
            {shown.map((album) => (
              <li key={album.id}>
                <a href={searchAddress({ ...EMPTY, album: album.id })}>
                  {picture(album.cover)}
                  {album.name}
                  <small class="dim">{count(album.photos, t("item"), t("items"))}</small>
                </a>
              </li>
            ))}
          </ul>
        </section>
      )}
      {people.length > 0 && (
        <section>
          <StripTitle name={t("People")} address={PEOPLE} />
          <ul class="strip persons">
            {people.slice(0, IN_STRIP).map(({ name, face, photos }) => (
              <li key={name}>
                <a href={searchAddress({ ...EMPTY, person: name })}>
                  <FaceTile id={face} />
                  {name}
                  <small class="dim">{number.format(photos)}</small>
                </a>
              </li>
            ))}
          </ul>
        </section>
      )}
      <section>
        <h2>{t("All collections")}</h2>
        <ul class="kinds">
          {collections(overview).map(({ name, address, icon }) => (
            <li key={address}>
              <a href={address}>
                {icon}
                {name}
              </a>
            </li>
          ))}
        </ul>
      </section>
    </main>
  );
}

function StripTitle({ name, address }: { name: string; address: string }) {
  return (
    <h2>
      {name}
      <a href={address}>
        {t("All")}<span class="hidden"> {name}</span>
      </a>
    </h2>
  );
}
