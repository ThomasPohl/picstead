import { useCallback, useEffect, useLayoutEffect, useState } from "preact/hooks";
import { type ImportExport, type Imports, type Overview, api } from "./api";
import { randomId } from "./edits";
import { count, fileSize } from "./format";
import { importProblem, importText, resultLines, unknownText, wanted } from "./import-text";
import { PageHeader } from "./page-header";
import { Dialog } from "./selection";

interface Props {
  areas: Overview["areas"];
  /** Changes with every new index */
  state: string | undefined;
  onError: (error: unknown) => void;
}

/** Exports from a cloud. The run has compared them, and copies what somebody confirms here. */
export function ImportPage({ areas, state, onError }: Props) {
  const [found, setFound] = useState<Imports | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  useLayoutEffect(() => window.scrollTo(0, 0), []);
  const load = useCallback(() => api.imports().then(setFound, onError), [onError]);
  useEffect(() => {
    if (state !== undefined) void load();
  }, [state, load]);

  async function stop(id: string) {
    setBusy(true);
    setProblem("");
    await api.stopImport(id).catch((error) => setProblem(importProblem(error)));
    await load();
    setBusy(false);
  }

  const areaName = (id: string) => areas.find((area) => area.id === id)?.name ?? id;
  const isOpen = ({ area, name }: ImportExport) =>
    found?.requests.some(
      (request) => request.area === area && request.export === name && !request.finished && !request.withdrawn,
    ) ?? false;
  return (
    <main class="tasks" aria-busy={!found && state !== undefined}>
      <PageHeader title="Import" back={["#aufgaben", "Aufgaben"]} />
      <p class="dim">
        Picstead vergleicht Exporte aus Google Fotos oder iCloud mit deinen Bildern. Erst wenn du es
        bestätigst, kopiert der nächste Lauf, was fehlt. Der Export selbst bleibt, wie er ist.
      </p>
      {problem && (
        <p role="alert" class="warning">
          {problem}
        </p>
      )}
      {found?.requests.map((request) => (
        <section key={request.id} class="task">
          {importText(request).map((text, index) => (
            <p key={text} class={index ? "warning" : undefined}>
              {text}
            </p>
          ))}
          {areas.length > 1 && <p class="dim">{areaName(request.area)}</p>}
          {!request.finished && !request.withdrawn && (
            <button type="button" disabled={busy} onClick={() => void stop(request.id)}>
              {request.copied ? "Anhalten" : "Zurückziehen"}
            </button>
          )}
        </section>
      ))}
      {found && !found.exports.length && (
        <p role="status">
          {found.areas.length
            ? `Kein Export gefunden. Lege ihn entpackt in einen eigenen Ordner unter ${found.areas
                .map((area) => `„${area}“`)
                .join(" oder ")} im Ordner für Importe. Der nächste Lauf prüft ihn.`
            : "Die Konfiguration erlaubt in deinen Bereichen keinen Import."}
        </p>
      )}
      {found?.exports.map((one) => (
        <section key={`${one.area}/${one.name}`} class="task">
          <h2>{one.name}</h2>
          <p class="dim">
            {areas.length > 1 && `Für ${areaName(one.area)}. `}
            {one.checked < one.total
              ? `${one.checked} von ${count(one.total, "Datei", "Dateien")} geprüft. Der nächste Lauf macht weiter.`
              : `${count(one.total, "Datei", "Dateien")} geprüft.`}
          </p>
          {one.packed > 0 && (
            <p class="warning">
              {count(one.packed, "Archiv ist", "Archive sind")} noch nicht entpackt und{" "}
              {one.packed === 1 ? "fehlt" : "fehlen"} hier.
            </p>
          )}
          <ul>
            {resultLines(one).map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          {unknownText(one) && <p class="dim">{unknownText(one)}</p>}
          {one.digest && !isOpen(one) && <Confirm one={one} area={areaName(one.area)} onDone={load} />}
        </section>
      ))}
    </main>
  );
}

interface ConfirmProps {
  one: ImportExport;
  area: string;
  onDone: () => Promise<void>;
}

function Confirm({ one, area, onDone }: ConfirmProps) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const { files, size } = wanted(one);
  const what = count(files, "Datei", "Dateien");
  if (!files) return null;

  async function start() {
    setBusy(true);
    setProblem("");
    try {
      await api.startImport({ id: randomId(), area: one.area, export: one.name, digest: one.digest });
      setAsking(false);
    } catch (error) {
      setProblem(importProblem(error));
    }
    await onDone();
    setBusy(false);
  }

  return (
    <p>
      <button type="button" class="primary" onClick={() => setAsking(true)}>
        {what} übernehmen
        <span class="hidden"> aus {one.name}</span>
      </button>
      {asking && (
        <Dialog title="Wirklich übernehmen?" onClose={() => setAsking(false)}>
          <p>
            Der nächste Lauf kopiert {what} ({fileSize(size)}) in den Bereich {area}, in den Ordner
            „Import/{one.name}“. Vorhandene Dateien bleiben, wie sie sind.
          </p>
          {one.results.better && (
            <p class="dim">
              Ist eine Fassung größer als die vorhandene, liegen danach beide da. Unter „Doppelte Bilder“
              entscheidest du, welche bleibt.
            </p>
          )}
          {problem && (
            <p role="alert" class="warning">
              {problem}
            </p>
          )}
          <p class="choices">
            <button type="button" class="primary" disabled={busy} onClick={() => void start()}>
              Übernehmen
            </button>
          </p>
        </Dialog>
      )}
    </p>
  );
}
