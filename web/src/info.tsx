import { Fragment } from "preact";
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
import { TagDialog, changeTags } from "./tag-dialog";
import { count, errorText, fileSize, number, playTime, takenAt } from "./format";

const SOURCES: Record<string, string> = {
  hand: "Von Hand",
  exif: "Kamera",
  video: "Kamera",
  gps: "GPS",
  filename: "Dateiname",
  container: "Videodatei",
  export: "Google Fotos",
  folder: "Ordner",
  file: "Änderungsdatum der Datei",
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
    <section class="sheet" aria-label="Alle Angaben">
      <header>
        <h2>Alle Angaben</h2>
        <button type="button" class="round" aria-label="Angaben schließen" onClick={onClose}>
          ✕
        </button>
      </header>
      {info === "failed" && <p>Die Angaben lassen sich gerade nicht laden.</p>}
      {info && info !== "failed" && <Details photo={photo} info={info} onChanged={onChanged} />}
    </section>
  );
}

/** Shows who is in the photo and corrects names. The photo stays open. */
function People({ photo, first }: { photo: Photo; first: Info["faces"] }) {
  const [faces, setFaces] = useState(first);
  const [asking, setAsking] = useState<Info["faces"][number] | null>(null);
  const [known, setKnown] = useState<string[]>([]);
  const { busy, change } = usePeopleChange();

  function ask(face: Info["faces"][number]) {
    setAsking(face);
    // Without the list, a name can still be typed.
    api.suggestions().then(({ people }) => setKnown(people), () => {});
  }

  async function name({ id, whole }: Info["faces"][number], name: string | null) {
    const text = name ? `Das ist ${name}.` : "Dieses Gesicht hat keinen Namen.";
    // "Nobody" only means this face, because the others are not in sight.
    const all = whole && name !== null;
    // Loading the page again would close the photo.
    const reload = () => void api.info(photo).then((info) => setFaces(info.faces), () => {});
    if (await change({ faces: [id], whole: all, name }, text, reload)) setAsking(null);
  }

  return (
    <>
      <dt>Personen</dt>
      <dd class="persons">
        {faces.map((face) => (
          <button key={face.id} type="button" onClick={() => ask(face)}>
            <FaceTile id={face.id} />
            {face.name ?? "Name?"}
          </button>
        ))}
      </dd>
      {asking && (
        <PersonDialog
          title="Wer ist das?"
          faces={[asking.id]}
          first={[]}
          known={known.filter((name) => name !== asking.name)}
          hint={
            asking.whole && asking.others
              ? `Der Name gilt auch für ${count(asking.others, "andere Aufnahme", "andere Aufnahmen")} mit diesem Gesicht.`
              : "Der Name gilt nur für dieses Bild."
          }
          nobody="Kein Name"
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
  const [asking, setAsking] = useState(false);
  const change = usePlaceChange();
  const reload = () => void api.info(photo).then(setInfo, () => {});
  const name = [info.place, info.country].filter(Boolean).join(", ");
  return (
    <>
      <dt>Ort</dt>
      <dd>
        {name ? (info.estimated ? `Vermutlich ${name}` : name) : "Unbekannt"}
        {info.estimated && <small>Geschätzt nach anderen Bildern</small>}
        {info.placeByHand && <small>Von Hand</small>}
        {info.placeNearby && <small>Eigener Ort in der Nähe</small>}
        <button type="button" class="link" onClick={() => setAsking(true)}>
          Ort festlegen
        </button>
      </dd>
      {asking && (
        <PlaceDialog
          position={info.claims.find(({ field }) => field === "position")?.value.replace(",", ", ")}
          onTown={async (town) => {
            if (await change([photo], town, reload)) setAsking(false);
          }}
          onClose={() => setAsking(false)}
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
      <dt>Bereich</dt>
      <dd>
        {info.area}
        {area && <small>{audience(area)}</small>}
        {info.home && <small>Die Datei liegt weiter in „{info.home}“</small>}
        {areas.length > 1 && (
          <button type="button" class="link" onClick={() => setAsking(true)}>
            Ändern
          </button>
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
        text: text ? "Beschreibung gespeichert." : "Eigene Beschreibung entfernt.",
        undo: () => void undo().then(reload, failed),
      });
      await reload();
      setAsking(false);
    } catch (error) {
      failed(error);
    }
  }

  return (
    <>
      <dt>Beschreibung</dt>
      <dd>
        {caption && <span class="caption">{caption.text}</span>}
        {caption && <small>{caption.hand ? "Von Hand" : "In der Datei"}</small>}
        <button type="button" class="link" onClick={() => setAsking(true)}>
          {caption ? "Ändern" : "Hinzufügen"}
        </button>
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
  return (
    <>
      <dt>Zählerstand</dt>
      <dd>
        {kind && value && `${seriesName({ kind, register: register ?? null })}: ${amount(value, kind)}`}
        {reading && !value && "Nicht lesbar"}
        {reading?.value && <small>{reading.hand ? "Von Hand" : "Automatisch gelesen"}</small>}
        <button type="button" class="link" onClick={() => setAsking(true)}>
          {value ? "Ändern" : "Eintragen"}
        </button>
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

const CREDITS = { hand: "Von Hand", camera: "Kamera zugeordnet", exif: "In der Datei" };

/** Shows and changes who took the photo. It stays open. */
function Photographer({ photo, first }: { photo: Photo; first: Info["photographer"] }) {
  const [by, setBy] = useState(first);
  const [asking, setAsking] = useState(false);
  const change = usePhotographerChange();
  const reload = () => void api.info(photo).then((info) => setBy(info.photographer), () => {});
  return (
    <>
      <dt>Fotografiert von</dt>
      <dd>
        {by ? by.name : "Unbekannt"}
        {by && <small>{CREDITS[by.source]}</small>}
        <button type="button" class="link" onClick={() => setAsking(true)}>
          {by ? "Ändern" : "Name festlegen"}
        </button>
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

  return (
    <>
      <dt>Schlagwörter</dt>
      <dd class="choices">
        {tags.map((tag) => (
          <button
            key={tag}
            type="button"
            aria-label={`Schlagwort ${tag} entfernen`}
            disabled={busy}
            onClick={() => void change([tag], false)}
          >
            {tag} ✕
          </button>
        ))}
        <button type="button" disabled={busy} onClick={() => setAdding(true)}>
          Hinzufügen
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
        <dt>Alle Metadaten</dt>
        <dd>Noch nicht gelesen. Sie folgen in einem der nächsten Läufe.</dd>
      </>
    );
  }
  if (!metadata.length) return null;
  return (
    <dd>
      <details>
        <summary>Alle Metadaten der Datei ({metadata.length})</summary>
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
    info.duration && `${playTime(info.duration)} Minuten`,
    fileSize(info.size),
  ];
  const rows: [string, string | null | undefined][] = [
    ["Zu sehen, automatisch erkannt", info.contents.join(", ")],
    ["Koordinaten", claim("position")?.replace(",", ", ")],
    ["Kamera", claim("camera")],
    ["Objektiv", info.metadata?.find(([section, name]) => section === "EXIF" && name === "LensModel")?.[2]],
    ["Einstellungen", cameraSettings(info.metadata)],
    ["Datei", info.name],
    ["Ordner", info.folder.split("/").filter(Boolean).join(" / ")],
    ["Größe", shape.filter(Boolean).join(", ")],
  ];
  return (
    <dl>
      <dt>Aufgenommen</dt>
      {info.takenSource === null && <dd>Unbekannt</dd>}
      {taken.map(({ source, value }) => (
        <dd key={source} class={source === info.takenSource ? "counts" : "other"}>
          {takenAt(value)}
          <small>
            {SOURCES[source] ?? source}
            {source === info.takenSource && taken.length > 1 && ", gilt"}
          </small>
          {source !== info.takenSource && farApart(value, photo[1], isExact(source) && isExact(info.takenSource)) && (
            <button type="button" class="link" disabled={busy} onClick={() => void use(source)}>
              Diese Angabe verwenden
            </button>
          )}
        </dd>
      ))}
      <dd>
        <button type="button" class="link" onClick={() => setDating(true)}>
          Datum festlegen
        </button>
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
      {info.albums.length > 0 && <dt>{info.albums.length > 1 ? "Alben" : "Album"}</dt>}
      {info.albums.map(({ id, name }) => (
        <dd key={id}>
          {name}
          <AddressButton address={searchAddress({ ...EMPTY, album: id })}>Album öffnen</AddressButton>
        </dd>
      ))}
      {rows.map(
        ([name, value]) =>
          value && (
            <Fragment key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
              {name === "Koordinaten" && position && (
                <dd>
                  <AddressButton address={mapAddress(position[1], position[0])}>
                    Auf der Karte zeigen
                  </AddressButton>
                </dd>
              )}
            </Fragment>
          ),
      )}
      <AllMetadata metadata={info.metadata} />
    </dl>
  );
}
