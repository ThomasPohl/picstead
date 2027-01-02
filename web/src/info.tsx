import { type ComponentChildren, Fragment } from "preact";
import { useContext, useEffect, useState } from "preact/hooks";
import { type Info, type Photo, type TakenSource, api } from "./api";
import { CaptionDialog } from "./caption-dialog";
import { AreaDialog, AreasContext, audience, useAreaChange } from "./area-dialog";
import { farApart, isExact } from "./dates";
import { DateDialog, useDateChange } from "./date-dialog";
import { mapAddress } from "./map-page";
import { EMPTY, searchAddress } from "./search";
import { useEdits } from "./edits-hook";
import { useNotify } from "./notify";
import { FaceTile, PersonDialog, usePeopleChange } from "./people-page";
import { cameraSettings, metadataName, metadataValue, sections } from "./metadata";
import { amount, seriesName } from "./meters";
import { MeterDialog, useMeterChange } from "./meters-page";
import { PhotographerDialog, usePhotographerChange } from "./photographer-dialog";
import { PlaceDialog, usePlaceChange } from "./place-dialog";
import { RawDetails } from "./raw-data";
import { isExpert } from "./expert";
import { MayChange } from "./rights";
import { TagDialog, changeTags } from "./tag-dialog";
import { count, errorText, fileSize, number, playTime, takenAt } from "./format";
import { t } from "./i18n";
import { contentName, countryName, townName } from "./names";

const SOURCES: Record<string, string> = {
  hand: t("By hand"),
  exif: t("Camera"),
  video: t("Camera"),
  gps: "GPS",
  filename: t("File name"),
  container: t("Video file"),
  export: t("Google Photos"),
  folder: t("Folder"),
  file: t("Modification date of the file"),
};
/** From the most to the least trusted source, see backend/nightly/run.py */
const ORDER = Object.keys(SOURCES);

interface Props {
  photo: Photo;
  onClose: () => void;
  /** The photo now has another place in the timeline. */
  onChanged: () => void;
}

/** Everything known about a photo and where it comes from */
export function InfoSheet({ photo, onClose, onChanged }: Props) {
  const [info, setInfo] = useState<Info | "failed" | null>(null);
  useEffect(() => {
    let gone = false;
    api
      .info(photo)
      .catch(() => "failed" as const)
      .then((answer) => {
        if (!gone) setInfo(answer);
      });
    return () => {
      gone = true;
    };
  }, [photo]);
  return (
    <section class="sheet" aria-label={t("All details")}>
      <header>
        <h2>{t("All details")}</h2>
        <button type="button" class="round" aria-label={t("Close details")} onClick={onClose}>
          ✕
        </button>
      </header>
      {info === "failed" && <p>{t("The details cannot be loaded at the moment.")}</p>}
      {info && info !== "failed" && <Details photo={photo} info={info} onChanged={onChanged} />}
    </section>
  );
}

interface ChangeButtonProps {
  disabled?: boolean;
  onClick: () => void;
  children: ComponentChildren;
}

/** Missing for accounts that only view photos */
function ChangeButton({ disabled, onClick, children }: ChangeButtonProps) {
  if (!useContext(MayChange)) return null;
  return (
    <button type="button" class="link" disabled={disabled} onClick={onClick}>
      {children}
    </button>
  );
}

/** Shows who is in the photo and corrects names. The photo stays open. */
function People({ photo, first }: { photo: Photo; first: Info["faces"] }) {
  const [faces, setFaces] = useState(first);
  const [asking, setAsking] = useState<Info["faces"][number] | null>(null);
  const [known, setKnown] = useState<string[]>([]);
  const { busy, change } = usePeopleChange();
  const mayChange = useContext(MayChange);

  function ask(face: Info["faces"][number]) {
    setAsking(face);
    // Without the list, a name can still be typed.
    api.suggestions().then(({ people }) => setKnown(people), () => {});
  }

  async function name({ id, whole }: Info["faces"][number], name: string | null) {
    const text = name ? t("This is {name}.", { name }) : t("This face has no name.");
    // "Nobody" only means this face, because the others are not in sight.
    const all = whole && name !== null;
    // Loading the page again would close the photo.
    const reload = () => void api.info(photo).then((info) => setFaces(info.faces), () => {});
    if (await change({ faces: [id], whole: all, name }, text, reload)) setAsking(null);
  }

  if (!mayChange) {
    const named = faces.filter(({ name }) => name);
    if (!named.length) return null;
    return (
      <>
        <dt>{t("People")}</dt>
        <dd class="persons">
          {named.map(({ id, name }) => (
            <span key={id}>
              <FaceTile id={id} />
              {name}
            </span>
          ))}
        </dd>
      </>
    );
  }
  return (
    <>
      <dt>{t("People")}</dt>
      <dd class="persons">
        {faces.map((face) => (
          <button key={face.id} type="button" onClick={() => ask(face)}>
            <FaceTile id={face.id} />
            {face.name ?? t("Name?")}
          </button>
        ))}
      </dd>
      {asking && (
        <PersonDialog
          title={t("Who is this?")}
          faces={[asking.id]}
          first={[]}
          known={known.filter((name) => name !== asking.name)}
          hint={
            asking.whole && asking.others
              ? t("The name also applies to {others} with this face.", { others: count(asking.others, t("other item"), t("other items")) })
              : t("The name applies to this photo only. From the next run on, similar faces can follow.")
          }
          nobody={t("No name")}
          busy={busy}
          onName={(chosen) => void name(asking, chosen)}
          onClose={() => setAsking(null)}
        />
      )}
    </>
  );
}

/** Shows and changes the town. The photo stays open. */
function Place({ photo, first }: { photo: Photo; first: Info }) {
  const [info, setInfo] = useState(first);
  const [asking, setAsking] = useState<"" | "town" | "name">("");
  const change = usePlaceChange();
  const reload = () => void api.info(photo).then(setInfo, () => {});
  const position = info.claims.find(({ field }) => field === "position")?.value.replace(",", ", ");
  const around = info.placeNear !== info.place ? info.placeNear : null;
  const name = [townName(info.place ?? ""), townName(around ?? ""), countryName(info.country ?? "")].filter(Boolean).join(", ");
  return (
    <>
      <dt>{t("Place")}</dt>
      <dd>
        {name ? (info.estimated ? t("Probably {name}", { name }) : name) : t("Unknown")}
        {info.estimated && <small>{t("Estimated from other photos")}</small>}
        {info.placeByHand && <small>{t("By hand")}</small>}
        {info.placeNearby && <small>{t("Own place nearby")}</small>}
        {position && !info.placeOwn && (
          <ChangeButton onClick={() => setAsking("name")}>
            {t("Name this place")}
          </ChangeButton>
        )}
        <ChangeButton onClick={() => setAsking("town")}>
          {t("Set place")}
        </ChangeButton>
      </dd>
      {asking && (
        <PlaceDialog
          position={position}
          naming={asking === "name"}
          onTown={async (town) => {
            if (await change([photo], town, reload)) setAsking("");
          }}
          onClose={() => setAsking("")}
        />
      )}
    </>
  );
}

/** Shows who sees the photo and changes that */
function Area({ photo, info, onChanged }: Omit<DetailsProps, "onClose">) {
  const areas = useContext(AreasContext);
  const [asking, setAsking] = useState(false);
  const change = useAreaChange(onChanged);
  const area = areas.find(({ name }) => name === info.area);
  return (
    <>
      <dt>{t("Area")}</dt>
      <dd>
        {info.area}
        {area && <small>{audience(area)}</small>}
        {info.home && <small>{t("The file still lies in “{area}”.", { area: info.home })}</small>}
        {areas.length > 1 && (
          <ChangeButton onClick={() => setAsking(true)}>
            {t("Change")}
          </ChangeButton>
        )}
      </dd>
      {asking && (
        <AreaDialog
          onArea={async (chosen) => {
            if (await change([photo], chosen)) setAsking(false);
          }}
          onClose={() => setAsking(false)}
        />
      )}
    </>
  );
}

/** Shows and changes the caption. The photo stays open. */
function Caption({ photo, first }: { photo: Photo; first: Info["caption"] }) {
  const edits = useEdits();
  const notify = useNotify();
  const [caption, setCaption] = useState(first);
  const [asking, setAsking] = useState(false);
  const reload = () => api.info(photo).then((info) => setCaption(info.caption), () => {});
  const failed = (error: unknown) => notify({ text: errorText(error) });

  async function save(text: string | null) {
    try {
      const undo = await edits.changeCaption(photo[0], text);
      notify({
        text: text ? t("Description saved.") : t("Own description removed."),
        undo: () => void undo().then(reload, failed),
      });
      await reload();
      setAsking(false);
    } catch (error) {
      failed(error);
    }
  }

  const mayChange = useContext(MayChange);
  if (!mayChange && !caption) return null;
  return (
    <>
      <dt>{t("Description")}</dt>
      <dd>
        {caption && <span class="caption">{caption.text}</span>}
        {caption && <small>{caption.hand ? t("By hand") : t("In the file")}</small>}
        <ChangeButton onClick={() => setAsking(true)}>
          {caption ? t("Change") : t("Add")}
        </ChangeButton>
      </dd>
      {asking && <CaptionDialog caption={caption} onSave={save} onClose={() => setAsking(false)} />}
    </>
  );
}

/** Shows and changes what a photo of a meter says. It stays open. */
function Meter({ photo, first }: { photo: Photo; first: Info["reading"] }) {
  const [reading, setReading] = useState(first);
  const [asking, setAsking] = useState(false);
  const change = useMeterChange();
  const reload = () => void api.info(photo).then((info) => setReading(info.reading), () => {});
  const { kind, value, register } = reading ?? {};
  const mayChange = useContext(MayChange);
  if (!mayChange && !reading) return null;
  return (
    <>
      <dt>{t("Meter reading")}</dt>
      <dd>
        {kind && value && `${seriesName({ kind, register: register ?? null })}: ${amount(value, kind)}`}
        {reading && !value && t("Not readable")}
        {reading?.value && <small>{reading.hand ? t("By hand") : t("Read automatically")}</small>}
        <ChangeButton onClick={() => setAsking(true)}>
          {value ? t("Change") : t("Enter")}
        </ChangeButton>
      </dd>
      {asking && (
        <MeterDialog
          photo={photo}
          reading={reading}
          known={[]}
          onEntry={async (entry) => {
            if (await change(photo, entry, reload)) setAsking(false);
          }}
          onClose={() => setAsking(false)}
        />
      )}
    </>
  );
}

const CREDITS = { hand: t("By hand"), camera: t("Assigned to the camera"), exif: t("In the file") };

/** Shows and changes who took the photo. It stays open. */
function Photographer({ photo, first }: { photo: Photo; first: Info["photographer"] }) {
  const [by, setBy] = useState(first);
  const [asking, setAsking] = useState(false);
  const change = usePhotographerChange();
  const reload = () => void api.info(photo).then((info) => setBy(info.photographer), () => {});
  return (
    <>
      <dt>{t("Taken by")}</dt>
      <dd>
        {by ? by.name : t("Unknown")}
        {by && <small>{CREDITS[by.source]}</small>}
        <ChangeButton onClick={() => setAsking(true)}>
          {by ? t("Change") : t("Set name")}
        </ChangeButton>
      </dd>
      {asking && (
        <PhotographerDialog
          onName={async (name) => {
            if (await change([photo], name, reload)) setAsking(false);
          }}
          onClose={() => setAsking(false)}
        />
      )}
    </>
  );
}

/** Adds and removes tags. The photo stays open. */
function Tags({ photo, first }: { photo: Photo; first: string[] }) {
  const edits = useEdits();
  const notify = useNotify();
  const [tags, setTags] = useState(first);
  const [busy, setBusy] = useState(false);
  const [adding, setAdding] = useState(false);

  async function change(names: string[], present: boolean) {
    setBusy(true);
    try {
      await changeTags(edits, [photo], names, present);
      setTags((await api.info(photo)).tags);
      setAdding(false);
    } catch (error) {
      notify({ text: errorText(error) });
    }
    setBusy(false);
  }

  const mayChange = useContext(MayChange);
  if (!mayChange) {
    if (!tags.length) return null;
    return (
      <>
        <dt>{t("Tags")}</dt>
        <dd>{tags.join(", ")}</dd>
      </>
    );
  }
  return (
    <>
      <dt>{t("Tags")}</dt>
      <dd class="choices">
        {tags.map((tag) => (
          <button
            key={tag}
            type="button"
            aria-label={t("Remove tag {tag}", { tag })}
            disabled={busy}
            onClick={() => void change([tag], false)}
          >
            {tag} ✕
          </button>
        ))}
        <button type="button" disabled={busy} onClick={() => setAdding(true)}>
          {t("Add")}
        </button>
        {adding && (
          <TagDialog
            busy={busy}
            without={tags}
            onAdd={(names) => void change(names, true)}
            onClose={() => setAdding(false)}
          />
        )}
      </dd>
    </>
  );
}

/** Replaces the entry of the photo, so that "back" leads to the timeline. */
function AddressButton({ address, children }: { address: string; children: string }) {
  if (location.hash === address) return null;
  return (
    <button type="button" class="link" onClick={() => location.replace(address)}>
      {children}
    </button>
  );
}

/** Everything in the file, also what Picstead does not use */
function AllMetadata({ metadata }: Pick<Info, "metadata">) {
  if (!metadata) {
    return (
      <>
        <dt>{t("All metadata")}</dt>
        <dd>{t("Not read yet. They follow in one of the next runs.")}</dd>
      </>
    );
  }
  if (!metadata.length) return null;
  return (
    <dd>
      <details>
        <summary>{t("All metadata of the file ({count})", { count: metadata.length })}</summary>
        {sections(metadata).map(([section, entries]) => (
          <table key={section}>
            <caption>{section}</caption>
            <tbody>
              {entries.map(([, name, value], index) => (
                <tr key={index}>
                  <th scope="row" title={name}>
                    {metadataName(name)}
                  </th>
                  <td>{metadataValue(name, value)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ))}
      </details>
    </dd>
  );
}

interface DetailsProps extends Omit<Props, "onClose"> {
  info: Info;
}

function Details({ photo, info, onChanged }: DetailsProps) {
  const [dating, setDating] = useState(false);
  const [busy, setBusy] = useState(false);
  const changeDates = useDateChange(onChanged);

  async function use(source: string) {
    setBusy(true);
    await changeDates([photo], { source: source as TakenSource });
    setBusy(false);
  }
  const claim = (field: string) => info.claims.find((item) => item.field === field)?.value;
  const position = claim("position")?.split(",").map(Number);
  const taken = info.claims
    .filter(({ field }) => field === "taken_at")
    .sort((a, b) => ORDER.indexOf(a.source) - ORDER.indexOf(b.source));
  const shape = [
    info.width && info.height && `${number.format(info.width)} × ${number.format(info.height)}`,
    info.duration && t("{duration} minutes", { duration: playTime(info.duration) }),
    fileSize(info.size),
  ];
  const rows: [string, string | null | undefined][] = [
    [t("Visible, recognized automatically"), info.contents.map(contentName).join(", ")],
    [t("Coordinates"), claim("position")?.replace(",", ", ")],
    [t("Camera"), claim("camera")],
    [t("Lens"), info.metadata?.find(([section, name]) => section === "EXIF" && name === "LensModel")?.[2]],
    [t("Settings"), cameraSettings(info.metadata)],
    [t("File"), info.name],
    [t("Folder"), info.folder.split("/").filter(Boolean).join(" / ")],
    [t("Size"), shape.filter(Boolean).join(", ")],
  ];
  return (
    <dl>
      <dt>{t("Taken")}</dt>
      {info.takenSource === null && <dd>{t("Unknown")}</dd>}
      {taken.map(({ source, value }) => (
        <dd key={source} class={source === info.takenSource ? "counts" : "other"}>
          {takenAt(value)}
          <small>
            {SOURCES[source] ?? source}
            {source === info.takenSource && taken.length > 1 && t(", applies")}
          </small>
          {source !== info.takenSource && farApart(value, photo[1], isExact(source) && isExact(info.takenSource)) && (
            <ChangeButton disabled={busy} onClick={() => void use(source)}>
              {t("Use this")}
            </ChangeButton>
          )}
        </dd>
      ))}
      <dd>
        <ChangeButton onClick={() => setDating(true)}>
          {t("Set date")}
        </ChangeButton>
        {dating && (
          <DateDialog
            photos={[photo]}
            sources={false}
            onChange={async (change) => {
              if (await changeDates([photo], change)) setDating(false);
            }}
            onClose={() => setDating(false)}
          />
        )}
      </dd>
      <Caption photo={photo} first={info.caption} />
      {info.faces.length > 0 && <People photo={photo} first={info.faces} />}
      <Tags photo={photo} first={info.tags} />
      <Place photo={photo} first={info} />
      <Photographer photo={photo} first={info.photographer} />
      <Area photo={photo} info={info} onChanged={onChanged} />
      {(info.reading || info.meters) && photo[3] === 0 && <Meter photo={photo} first={info.reading} />}
      {info.albums.length > 0 && <dt>{info.albums.length > 1 ? t("Albums") : t("Album")}</dt>}
      {info.albums.map(({ id, name }) => (
        <dd key={id}>
          {name}
          <AddressButton address={searchAddress({ ...EMPTY, album: id })}>{t("Open album")}</AddressButton>
        </dd>
      ))}
      {rows.map(
        ([name, value]) =>
          value && (
            <Fragment key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
              {name === t("Coordinates") && position && (
                <dd>
                  <AddressButton address={mapAddress(position[1], position[0])}>
                    {t("Show on the map")}
                  </AddressButton>
                </dd>
              )}
            </Fragment>
          ),
      )}
      <AllMetadata metadata={info.metadata} />
      {isExpert() && photo[3] === 0 && <RawDetails photo={photo} />}
    </dl>
  );
}
